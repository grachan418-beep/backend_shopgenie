from django.urls import path
from .views import ShopViewSet

shop_list = ShopViewSet.as_view({"get": "list"})
shop_detail = ShopViewSet.as_view({"get": "retrieve"})
shop_my_shop = ShopViewSet.as_view({"get": "my_shop", "patch": "my_shop"})
shop_dashboard = ShopViewSet.as_view({"get": "dashboard"})
shop_resubmit = ShopViewSet.as_view({"post": "resubmit"})

urlpatterns = [
    path("", shop_list, name="shop-list"),
    path("my_shop/", shop_my_shop, name="shop-my-shop"),
    path("my_shop/resubmit/", shop_resubmit, name="shop-my-shop-resubmit"),
    path("dashboard/", shop_dashboard, name="shop-dashboard"),
    path("<int:pk>/", shop_detail, name="shop-detail"),
]
