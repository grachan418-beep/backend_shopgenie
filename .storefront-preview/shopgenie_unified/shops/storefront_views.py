import json

from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import permissions, serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from accounts.models import Shop
from admin_panel.models import log_admin_action
from admin_panel.permissions import IsDeveloper
from customer_activity.authentication import CustomerSessionAuthentication
from products.models import Product
from .models import ShopReview, ShopReviewReport, ShopReviewResponse, ShopStorefrontChangeRequest
from .serializers import ShopOwnerSerializer, ShopPublicSerializer
from .storefront import opening_status
from .views import IsShopOwner


class ReviewInput(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=1200, required=False, default="", allow_blank=True)


class ReplyInput(serializers.Serializer):
    body = serializers.CharField(max_length=1200)


class ReasonInput(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


def validated(form, data):
    form = form(data=data)
    form.is_valid(raise_exception=True)
    return form.validated_data


class ReviewThrottle(UserRateThrottle):
    rate = "20/hour"
    scope = "storefront-feedback"


def public_shop(pk):
    return get_object_or_404(Shop, pk=pk, status=Shop.Status.PUBLISHED)


def owned(request):
    return get_object_or_404(Shop, owner=request.user)


def summary(shop):
    counts = dict(shop.reviews.filter(hidden=False).values_list("rating").annotate(total=Count("pk")))
    total = sum(counts.values())
    return {"review_count": total,
            "average_rating": round(sum(k*v for k,v in counts.items()) / total, 2) if total else None,
            "distribution": {str(k): counts.get(k, 0) for k in range(1, 6)}}


def reviews(shop, params):
    qs = shop.reviews.filter(hidden=False).select_related("reply")
    rating = params.get("rating")
    if rating:
        if rating not in ("1","2","3","4","5"):
            raise ValidationError("Choose a rating from 1 to 5.")
        qs = qs.filter(rating=rating)
    order = {"highest": "-rating", "lowest": "rating", "recent": "-updated_at"}.get(params.get("sort", "recent"))
    if not order:
        raise ValidationError("Unknown review sort.")
    return [review_data(r) for r in qs.order_by(order, "-pk")]


def review_data(r):
    reply = getattr(r, "reply", None)
    return {"id": r.pk, "rating": r.rating, "comment": r.comment, "updated_at": r.updated_at,
            "reply": {"id": reply.pk, "body": reply.body} if reply and not reply.hidden else None}


def change_data(change):
    return {"id": change.pk, "shop_name": change.shop.name, "changes": change.changes, "status": change.status,
            "reason": change.decision_reason, "updated_at": change.updated_at}


class PublicStorefront(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk):
        shop = public_shop(pk)
        data = dict(ShopPublicSerializer(shop).data)
        for field in ("phone", "rating"):
            data.pop(field, None)
        presentation = ShopOwnerSerializer(shop, context={"request": request}).data
        for field in ("logo", "cover_image", "landmark", "business_timezone", "weekly_hours",
                      "temporarily_closed", "closed_until", "closure_message"):
            data[field] = presentation[field]
        products = shop.products.filter(status=Product.Status.PUBLISHED)
        return Response({**data, **summary(shop), "opening_status": opening_status(shop),
                         "product_count": products.count(), "available_count": products.filter(stock_quantity__gt=0).count()})


class PublicReviews(PublicStorefront):
    def get(self, request, pk):
        return Response(reviews(public_shop(pk), request.query_params))


class MyReview(APIView):
    authentication_classes = [CustomerSessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ReviewThrottle]

    def get(self, request, pk):
        review = public_shop(pk).reviews.filter(customer=request.user).first()
        return Response(review_data(review) if review else {})

    def put(self, request, pk):
        shop = public_shop(pk)
        if shop.owner_id == request.user.pk:
            raise PermissionDenied("You cannot review your own shop.")
        review, _ = ShopReview.objects.update_or_create(shop=shop, customer=request.user,
            defaults=validated(ReviewInput, request.data))
        return Response(review_data(review))

    def delete(self, request, pk):
        public_shop(pk).reviews.filter(customer=request.user).delete()
        return Response(status=204)


class OwnerStorefront(APIView):
    permission_classes = [IsShopOwner]

    def get(self, request):
        shop = owned(request)
        return Response({**ShopOwnerSerializer(shop, context={"request": request}).data, **summary(shop),
                         "change_requests": [change_data(c) for c in shop.change_requests.order_by("-updated_at")[:10]]})

    def post(self, request):
        try:
            values = json.loads(request.data.get("settings", "{}"))
        except (TypeError, ValueError):
            raise ValidationError("Invalid storefront settings.")
        if not isinstance(values, dict):
            raise ValidationError("Invalid storefront settings.")
        values.update({key: value for key, value in request.FILES.items() if key in ("logo", "cover_image")})
        return self.save_settings(request, values)

    def patch(self, request):
        return self.save_settings(request, request.data)

    def save_settings(self, request, values):
        serializer = ShopOwnerSerializer(owned(request), data=values, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return self.get(request)


class OwnerReviews(APIView):
    permission_classes = [IsShopOwner]
    def get(self, request):
        return Response(reviews(owned(request), request.query_params))


class OwnerReply(APIView):
    permission_classes = [IsShopOwner]
    throttle_classes = [ReviewThrottle]

    def put(self, request, pk):
        review = get_object_or_404(ShopReview, pk=pk, shop=owned(request), hidden=False)
        ShopReviewResponse.objects.update_or_create(review=review, defaults=validated(ReplyInput, request.data))
        return Response(review_data(review))

    def delete(self, request, pk):
        ShopReviewResponse.objects.filter(review_id=pk, review__shop=owned(request)).delete()
        return Response(status=204)


class CustomerReport(APIView):
    authentication_classes = [CustomerSessionAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ReviewThrottle]

    def eligible(self, request):
        return ShopReview.objects.filter(shop__status=Shop.Status.PUBLISHED, hidden=False)

    def post(self, request, pk, target):
        qs = self.eligible(request)
        if target == "review":
            lookup = {"review": get_object_or_404(qs, pk=pk)}
        elif target == "response":
            lookup = {"response": get_object_or_404(ShopReviewResponse, pk=pk, review__in=qs, hidden=False)}
        else:
            raise ValidationError("Unknown report target.")
        ShopReviewReport.objects.get_or_create(reporter=request.user, resolved=False, **lookup,
                                               defaults=validated(ReasonInput, request.data))
        return Response(status=204)


class OwnerReport(CustomerReport):
    authentication_classes = APIView.authentication_classes
    permission_classes = [IsShopOwner]
    def eligible(self, request):
        return owned(request).reviews.filter(hidden=False)


class Moderation(APIView):
    permission_classes = [IsDeveloper]

    def get(self, request):
        reports = ShopReviewReport.objects.select_related("review__shop","response__review__shop").order_by("-pk")
        items = []
        for report in reports:
            target = report.review or report.response
            items.append({"id": report.pk, "type": "review" if report.review_id else "response",
                          "shop_name": (report.review or target.review).shop.name,
                          "content": target.comment if report.review_id else target.body,
                          "hidden": target.hidden, "resolved": report.resolved, "reason": report.reason})
        return Response({"changes": [change_data(c) for c in ShopStorefrontChangeRequest.objects.select_related("shop").order_by("-pk")],
                         "reports": items})

    @transaction.atomic
    def post(self, request, kind, pk):
        reason = validated(ReasonInput, request.data)["reason"]
        action = request.data.get("action")
        if kind == "changes" and action in ("approve", "reject"):
            shop_id = get_object_or_404(ShopStorefrontChangeRequest, pk=pk).shop_id
            shop = Shop.objects.select_for_update().get(pk=shop_id)
            change = get_object_or_404(ShopStorefrontChangeRequest.objects.select_for_update(), pk=pk, status="PENDING")
            if action == "approve":
                serializer = ShopOwnerSerializer(shop, data=change.changes, partial=True)
                serializer.is_valid(raise_exception=True)
                for field, value in serializer.validated_data.items():
                    setattr(shop, field, value)
                shop.save(update_fields=[*serializer.validated_data, "updated_at"])
            change.status = "APPROVED" if action == "approve" else "REJECTED"
            change.decision_reason = reason
            change.save()
        elif kind == "reports" and action in ("hide", "restore", "resolve"):
            report = get_object_or_404(ShopReviewReport.objects.select_for_update(), pk=pk)
            if action != "resolve":
                target = report.review or report.response
                target.hidden = action == "hide"
                target.save(update_fields=["hidden"])
            report.resolved = True
            report.decision_reason = reason
            report.save(update_fields=["resolved", "decision_reason"])
        else:
            raise ValidationError("Unknown moderation action.")
        log_admin_action(actor_email=request.user.email, action="storefront."+action, target_model=kind, target_id=pk,
                         details={"reason": reason})
        return Response(status=204)
