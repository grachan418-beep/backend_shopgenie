from django.urls import path
from .views import ShopViewSet
from . import storefront_views as front

shop_list = ShopViewSet.as_view({"get": "list"})
shop_detail = ShopViewSet.as_view({"get": "retrieve"})
shop_my_shop = ShopViewSet.as_view({"get": "my_shop", "patch": "my_shop"})
shop_dashboard = ShopViewSet.as_view({"get": "dashboard"})
shop_resubmit = ShopViewSet.as_view({"post": "resubmit"})

urlpatterns = [
    path("<int:pk>/storefront/", front.PublicStorefront.as_view()),
    path("<int:pk>/reviews/", front.PublicReviews.as_view()),
    path("<int:pk>/my-review/", front.MyReview.as_view()),
    path("feedback/<str:target>/<int:pk>/report/", front.CustomerReport.as_view()),
    path("my_shop/storefront/", front.OwnerStorefront.as_view()),
    path("my_shop/reviews/", front.OwnerReviews.as_view()),
    path("my_shop/reviews/<int:pk>/reply/", front.OwnerReply.as_view()),
    path("my_shop/feedback/<str:target>/<int:pk>/report/", front.OwnerReport.as_view()),
    path("moderation/", front.Moderation.as_view()),
    path("moderation/<str:kind>/<int:pk>/", front.Moderation.as_view()),
    path("", shop_list, name="shop-list"),
    path("my_shop/", shop_my_shop, name="shop-my-shop"),
    path("my_shop/resubmit/", shop_resubmit, name="shop-my-shop-resubmit"),
    path("dashboard/", shop_dashboard, name="shop-dashboard"),
    path("<int:pk>/", shop_detail, name="shop-detail"),
]
