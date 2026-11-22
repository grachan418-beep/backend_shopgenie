from django_filters.rest_framework import DjangoFilterBackend
from django.db import transaction
from rest_framework import viewsets, permissions, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.exceptions import PermissionDenied
from accounts.models import Shop
from .models import Product, ProductImage
from .serializers import (
    ProductPublicSerializer,
    ProductOwnerSerializer,
    ProductWriteSerializer,
)
from .image_validators import validate_image_file
from .ai_sync import sync_product_to_ai, remove_product_from_ai


def is_owner_or_worker(user, shop):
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
    search_fields = ["name", "category"]
    ordering_fields = ["name", "category", "mrp", "selling_price", "created_at"]
    ordering = ["-created_at"]

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return ProductWriteSerializer
        user = self.request.user
        if user.is_authenticated and (user.is_owner or user.is_worker):
            return ProductOwnerSerializer
        return ProductPublicSerializer

    def get_queryset(self):
        qs = Product.objects.all()
        user = self.request.user
        if user.is_authenticated and (user.is_owner or user.is_worker):
            if user.is_worker and not user.can_view_products:
                return qs.none()
            shop = user.effective_shop
            if shop:
                return qs.filter(shop=shop)
        return qs.filter(
            status=Product.Status.PUBLISHED,
            shop__status=Shop.Status.PUBLISHED,
        )

    def create(self, request, *args, **kwargs):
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

    def perform_create(self, serializer):
        shop = serializer.validated_data["shop"]
        if not is_owner_or_worker(self.request.user, shop):
            raise PermissionDenied("You do not have permission to add products to this shop.")
        serializer.save()

    def perform_update(self, serializer):
        if not is_owner_or_worker(self.request.user, serializer.instance.shop):
            raise PermissionDenied()
        serializer.save()

    def perform_destroy(self, instance):
        if not is_owner_or_worker(self.request.user, instance.shop):
            raise PermissionDenied()
        prod_pk = instance.pk
        instance.delete()
        transaction.on_commit(lambda: remove_product_from_ai(prod_pk))


class ProductImageUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, product_id):
        try:
            product = Product.objects.get(pk=product_id)
        except Product.DoesNotExist:
            return Response({"detail": "Product not found."}, status=status.HTTP_404_NOT_FOUND)

        if not is_owner_or_worker(request.user, product.shop):
            raise PermissionDenied("You do not have permission to manage images for this product.")

        display_image = request.FILES.get("display_image")
        ai_images = request.FILES.getlist("ai_images") or request.FILES.getlist("ai_images[]")

        if not display_image and not ai_images:
            return Response(
                {"detail": "At least one of 'display_image' or 'ai_images' must be provided."},
                status=status.HTTP_400_BAD_REQUEST,
            )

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
                try:
                    old_disp.image.delete(save=False)
                except Exception:
                    pass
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
            replace_ai = str(
                request.data.get("replace_ai", request.data.get("replace", ""))
            ).lower() in ("true", "1")
            if replace_ai:
                if not (2 <= len(ai_images) <= 3):
                    return Response(
                        {"ai_images": [f"When replacing, between 2 and 3 AI images are required (received {len(ai_images)})."]},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                for old_ai in product.images.filter(kind=ProductImage.Kind.AI):
                    try:
                        old_ai.image.delete(save=False)
                    except Exception:
                        pass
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

        prod_pk = product.pk
        transaction.on_commit(lambda: sync_product_to_ai(prod_pk))

        return Response(
            ProductOwnerSerializer(product, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


class ProductImageDeleteView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, product_id, image_id):
        try:
            product = Product.objects.get(pk=product_id)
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

        try:
            image_obj.image.delete(save=False)
        except Exception:
            pass
        image_obj.delete()

        prod_pk = product.pk
        transaction.on_commit(lambda: sync_product_to_ai(prod_pk))

        return Response({"detail": "Image deleted successfully."}, status=status.HTTP_200_OK)
