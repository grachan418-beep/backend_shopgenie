from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .authentication import CustomerGoogleSessionView, CustomerGoogleStartView
from .views import (
    CustomerInbox, CustomerNearbyShopsView, CustomerSessionView, FollowedShopProductsView,
    FollowedShopsView, PreferencesView, SavedLocationsView, SavedProductsView, ShoppingListView,
)

router = SimpleRouter()
router.register("locations", SavedLocationsView, basename="customer-location")
router.register("notifications", CustomerInbox, basename="customer-notification")

urlpatterns = [
    path("session/google/start/", CustomerGoogleStartView.as_view()),
    path("session/google/", CustomerGoogleSessionView.as_view()),
    path("session/", CustomerSessionView.as_view()),
    path("saved-products/", SavedProductsView.as_view()),
    path("saved-products/<int:catalog_id>/", SavedProductsView.as_view()),
    path("followed-shops/", FollowedShopsView.as_view()),
    path("followed-shops/<int:catalog_id>/", FollowedShopsView.as_view()),
    path("followed-shops/<int:catalog_id>/products/", FollowedShopProductsView.as_view({"get": "list"})),
    path("nearby-shops/", CustomerNearbyShopsView.as_view()),
    path("shopping-list/", ShoppingListView.as_view()),
    path("shopping-list/<int:catalog_id>/", ShoppingListView.as_view()),
    path("notification-preferences/", PreferencesView.as_view()),
    path("", include(router.urls)),
]
