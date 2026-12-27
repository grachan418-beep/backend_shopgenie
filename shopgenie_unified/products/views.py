from django_filters.rest_framework import DjangoFilterBackend
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, permissions, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.exceptions import PermissionDenied, ValidationError
from .identity import barcode_key, identity
from accounts.models import Shop
from .models import Product, ProductImage
from .serializers import (
    ProductImageSerializer,
    ProductPublicSerializer,
    ProductOwnerSerializer,
    ProductWriteSerializer,
)
from .image_validators import validate_image_file
from .ai_sync import sync_product_to_ai, remove_product_from_ai


def is_owner_or_worker(user, shop):
    if not user.is_active:
        return False
    if user.is_owner and getattr(user, "owned_shop", None) == shop:
        return True
    if (
        user.is_worker
        and user.assigned_shop_id == shop.id
        and user.is_worker_active
        and user.can_manage_inventory
    ):
        return True
    return False


class ProductViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = Product.objects.all()
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ["shop", "category"]
    search_fields = ["name", "category", "brand", "size", "barcode"]
    ordering_fields = ["name", "category", "mrp", "selling_price", "created_at"]
    ordering = ["-created_at"]

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return ProductWriteSerializer
        user = self.request.user
        if user.is_authenticated and (user.is_owner or user.is_worker) and user.effective_shop:
            return ProductOwnerSerializer
        return ProductPublicSerializer

    def get_queryset(self):
        qs = Product.objects.select_related("shop").prefetch_related("images")
        if self.action in ("update", "partial_update"):
            qs = qs.select_for_update(of=("self",))
        user = self.request.user
        if user.is_authenticated and (user.is_owner or user.is_worker):
            if not user.is_active:
                return qs.none()
            if user.is_worker and not user.can_view_products:
                return qs.none()
            shop = user.effective_shop
            return qs.filter(shop=shop) if shop else qs.none()
        return qs.filter(
            status=Product.Status.PUBLISHED,
            shop__status=Shop.Status.PUBLISHED,
        )

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        if not isinstance(request.data, dict):
            raise ValidationError({"detail": "A product object is required."})
        client_uuid_raw = request.data.get("client_uuid")
        if client_uuid_raw:
            try:
                import uuid
                parsed_uuid = uuid.UUID(str(client_uuid_raw))
                existing = Product.objects.filter(client_uuid=parsed_uuid).first()
                if existing:
                    req_shop = request.data.get("shop")
                    same_shop = False
                    if req_shop is not None and str(existing.shop_id) == str(req_shop):
                        same_shop = True
                    elif req_shop is None and is_owner_or_worker(request.user, existing.shop):
                        same_shop = True
                    if same_shop and is_owner_or_worker(request.user, existing.shop):
                        return Response(
                            ProductOwnerSerializer(existing, context={"request": request}).data,
                            status=status.HTTP_200_OK,
                        )
            except (ValueError, TypeError):
                pass

        display_image = request.FILES.get("display_image")
        ai_images = request.FILES.getlist("ai_images") or request.FILES.getlist("ai_images[]")

        content_type = request.content_type or ""
        is_multipart = "multipart" in content_type.lower()
        has_image_files = bool(display_image or ai_images)

        # Enforce photo requirements when creating via multipart or when image files are submitted
        if has_image_files or is_multipart:
            errors = {}
            if not display_image:
                errors["display_image"] = ["Display image is required for new products."]
            else:
                try:
                    validate_image_file(display_image, "display_image")
                except Exception as exc:
                    detail = getattr(exc, "detail", {"display_image": [str(exc)]})
                    errors.update(detail)

            if not (2 <= len(ai_images) <= 3):
                errors["ai_images"] = [
                    f"Between 2 and 3 AI reference images are required (received {len(ai_images)})."
                ]
            else:
                for ai_file in ai_images:
                    try:
                        validate_image_file(ai_file, "ai_images")
                    except Exception as exc:
                        detail = getattr(exc, "detail", {"ai_images": [str(exc)]})
                        errors.update(detail)
                        break

            if errors:
                return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        shop = serializer.validated_data["shop"]
        if not is_owner_or_worker(self.request.user, shop):
            raise PermissionDenied("You do not have permission to add products to this shop.")

        self._check_duplicate(serializer, shop)
        product = serializer.save()

        if has_image_files and display_image:
            disp = ProductImage.objects.create(
                product=product,
                kind=ProductImage.Kind.DISPLAY,
                image=display_image,
                order=0,
            )
            product.image_url = request.build_absolute_uri(disp.image.url)
            product.save(update_fields=["image_url"])
            for idx, ai_file in enumerate(ai_images, start=1):
                ProductImage.objects.create(
                    product=product,
                    kind=ProductImage.Kind.AI,
                    image=ai_file,
                    order=idx,
                )
            # After all required images are saved, publish if still draft
            if product.status == Product.Status.DRAFT:
                product.status = Product.Status.PUBLISHED
                product.save(update_fields=["status"])
            prod_pk = product.pk
            transaction.on_commit(lambda: sync_product_to_ai(prod_pk))
        else:
            # Old JSON client without image fields: mark NOT_SYNCED
            product.ai_sync_status = Product.AISyncStatus.NOT_SYNCED
            product.save(update_fields=["ai_sync_status"])

        response_serializer = ProductOwnerSerializer(product, context={"request": request})
        headers = self.get_success_headers(response_serializer.data)
        return Response(response_serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    @staticmethod
    def _check_duplicate(serializer, shop):
        # Serialize competing registrations in the same shop, including retries
        # from different devices with different client UUIDs.
        Shop.objects.select_for_update().get(pk=shop.pk)
        data = serializer.validated_data
        current = serializer.instance
        if data.get("status", getattr(current, "status", None)) == Product.Status.ARCHIVED:
            return
        listings = Product.objects.filter(shop=shop).exclude(status=Product.Status.ARCHIVED)
        if current:
            listings = listings.exclude(pk=current.pk)
        candidate = Product(**{
            field: data.get(field, getattr(current, field, default))
            for field, default in (("name", ""), ("brand", ""), ("size", ""), ("unit", Product.Unit.PIECE), ("barcode", ""))
        })
        key = identity(candidate)
        code = barcode_key(candidate.barcode)
        for listing in listings.only("name", "brand", "size", "unit", "barcode").iterator():
            if code and barcode_key(listing.barcode) == code:
                raise ValidationError({"barcode": "This barcode is already registered in your shop."})
            other = identity(listing)
            if key[:4] == other[:4] and not (code and other[4]):
                raise ValidationError({"name": "This product is already in your shop. Update its stock instead."})

    def perform_create(self, serializer):
        shop = serializer.validated_data["shop"]
        if not is_owner_or_worker(self.request.user, shop):
            raise PermissionDenied("You do not have permission to add products to this shop.")
        serializer.save()

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        # Read the latest stock after any in-flight sale or adjustment.
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        if not is_owner_or_worker(self.request.user, serializer.instance.shop):
            raise PermissionDenied()
        if serializer.validated_data.get("shop", serializer.instance.shop) != serializer.instance.shop:
            raise PermissionDenied("A product cannot be moved to another shop.")
        old_status = serializer.instance.status
        if {"name", "brand", "size", "unit", "barcode", "status"} & serializer.validated_data.keys():
            self._check_duplicate(serializer, serializer.instance.shop)
        product = serializer.save()
        if product.status != old_status:
            action = sync_product_to_ai if product.status == Product.Status.PUBLISHED else remove_product_from_ai
            transaction.on_commit(lambda: action(product.pk))

    def perform_destroy(self, instance):
        if not is_owner_or_worker(self.request.user, instance.shop):
            raise PermissionDenied()
        prod_pk = instance.pk
        instance.delete()
        transaction.on_commit(lambda: remove_product_from_ai(prod_pk))


class ProductImageUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id)
        if not is_owner_or_worker(request.user, product.shop):
            raise PermissionDenied("You do not have permission to manage images for this product.")
        return Response({
            "images": ProductImageSerializer(
                product.images.all(), many=True, context={"request": request}
            ).data,
            "ai_sync_status": product.ai_sync_status,
        })

    @transaction.atomic
    def post(self, request, product_id):
        try:
            product = Product.objects.select_for_update().get(pk=product_id)
        except Product.DoesNotExist:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_owner_or_worker(request.user, product.shop):
            raise PermissionDenied("You do not have permission to manage images for this product.")

        display_image = request.FILES.get("display_image")
        ai_images = request.FILES.getlist("ai_images") or request.FILES.getlist("ai_images[]")

        if not display_image and not ai_images and request.data.get("retry") in ("true", "1"):
            if (product.status != Product.Status.PUBLISHED
                    or not product.images.filter(kind=ProductImage.Kind.DISPLAY).exists()
                    or product.images.filter(kind=ProductImage.Kind.AI).count() < 2):
                return Response({"detail": "Add a display image and at least two AI photos to a published product."},
                                status=status.HTTP_400_BAD_REQUEST)
            transaction.on_commit(lambda: sync_product_to_ai(product.pk))
            return Response({"detail": "Enrollment requested."}, status=status.HTTP_202_ACCEPTED)

        if not display_image and not ai_images:
            return Response(
                {"detail": "At least one of 'display_image' or 'ai_images' must be provided."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        replace_ai = str(
            request.data.get("replace_ai", request.data.get("replace", ""))
        ).lower() in ("true", "1")
        current_count = product.images.filter(kind=ProductImage.Kind.AI).count()
        if ai_images and (
            (replace_ai and not 2 <= len(ai_images) <= 3)
            or (not replace_ai and current_count + len(ai_images) > 3)
        ):
            return Response({"ai_images": ["Replace with 2-3 AI photos or add up to 3 total."]},
                            status=status.HTTP_400_BAD_REQUEST)

        errors = {}
        if display_image:
            try:
                validate_image_file(display_image, "display_image")
            except Exception as exc:
                detail = getattr(exc, "detail", {"display_image": [str(exc)]})
                errors.update(detail)

        if ai_images:
            for ai_file in ai_images:
                try:
                    validate_image_file(ai_file, "ai_images")
                except Exception as exc:
                    detail = getattr(exc, "detail", {"ai_images": [str(exc)]})
                    errors.update(detail)
                    break

        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        # Handle display image update/replacement
        if display_image:
            for old_disp in product.images.filter(kind=ProductImage.Kind.DISPLAY):
                if old_disp.image:
                    transaction.on_commit(lambda image=old_disp.image: image.delete(save=False), robust=True)
                old_disp.delete()

            disp = ProductImage.objects.create(
                product=product,
                kind=ProductImage.Kind.DISPLAY,
                image=display_image,
                order=0,
            )
            product.image_url = request.build_absolute_uri(disp.image.url)
            product.save(update_fields=["image_url"])
        # Handle AI images update/replacement/addition
        if ai_images:
            if replace_ai:
                for old_ai in product.images.filter(kind=ProductImage.Kind.AI):
                    if old_ai.image:
                        transaction.on_commit(lambda image=old_ai.image: image.delete(save=False), robust=True)
                    old_ai.delete()

                for idx, ai_file in enumerate(ai_images, start=1):
                    ProductImage.objects.create(
                        product=product,
                        kind=ProductImage.Kind.AI,
                        image=ai_file,
                        order=idx,
                    )
            else:
                current_count = product.images.filter(kind=ProductImage.Kind.AI).count()
                for idx, ai_file in enumerate(ai_images, start=current_count + 1):
                    ProductImage.objects.create(
                        product=product,
                        kind=ProductImage.Kind.AI,
                        image=ai_file,
                        order=idx,
                    )

        # If the product is still a draft but now has the required images, publish it
        if product.status == Product.Status.DRAFT and product.images.filter(kind=ProductImage.Kind.DISPLAY).exists() and product.images.filter(kind=ProductImage.Kind.AI).count() >= 2:
            product.status = Product.Status.PUBLISHED
            product.save(update_fields=["status"])

        product.ai_sync_status = Product.AISyncStatus.NOT_SYNCED
        product.ai_synced_at = None
        product.save(update_fields=["ai_sync_status", "ai_synced_at"])
        prod_pk = product.pk
        transaction.on_commit(lambda: sync_product_to_ai(prod_pk))

        return Response(
            ProductOwnerSerializer(product, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


class ProductImageDeleteView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, product_id, image_id):
        product = get_object_or_404(Product, pk=product_id)
        if not is_owner_or_worker(request.user, product.shop):
            raise PermissionDenied("You do not have permission to manage images for this product.")
        image = get_object_or_404(product.images, pk=image_id)
        if request.query_params.get("signed") == "1":
            from shopgenie.storage import PrivateMediaStorage
            if not isinstance(image.image.storage, PrivateMediaStorage):
                return Response({"detail": "Signed media unavailable."}, status=503)
            try:
                url = image.image.storage.signed_url(image.image.name)
            except (OSError, ValueError):
                return Response({"detail": "Signed media unavailable."}, status=503)
            return Response({"url": url, "expires_in": 60}, headers={"Cache-Control": "private, no-store"})
        try:
            file = image.image.open("rb")
        except (OSError, ValueError):
            return Response({"detail": "Image unavailable."}, status=status.HTTP_404_NOT_FOUND)
        response = FileResponse(file)
        response["Cache-Control"] = "private, no-store"
        return response

    @transaction.atomic
    def delete(self, request, product_id, image_id):
        try:
            product = Product.objects.select_for_update().get(pk=product_id)
        except Product.DoesNotExist:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_owner_or_worker(request.user, product.shop):
            raise PermissionDenied("You do not have permission to manage images for this product.")

        try:
            image_obj = product.images.get(pk=image_id)
        except ProductImage.DoesNotExist:
            return Response({"detail": "Image not found."}, status=status.HTTP_404_NOT_FOUND)

        if image_obj.kind == ProductImage.Kind.DISPLAY:
            return Response(
                {"detail": "Cannot remove the display image without replacing it."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if image_obj.kind == ProductImage.Kind.AI:
            remaining = product.images.filter(kind=ProductImage.Kind.AI).exclude(pk=image_id).count()
            if remaining < 2:
                return Response(
                    {"detail": "Cannot drop below 2 AI reference images."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if image_obj.image:
            transaction.on_commit(lambda: image_obj.image.delete(save=False), robust=True)
        image_obj.delete()

        product.ai_sync_status = Product.AISyncStatus.NOT_SYNCED
        product.ai_synced_at = None
        product.save(update_fields=["ai_sync_status", "ai_synced_at"])
        prod_pk = product.pk
        transaction.on_commit(lambda: sync_product_to_ai(prod_pk))

        return Response({"detail": "Image deleted successfully."}, status=status.HTTP_200_OK)
