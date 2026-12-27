import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:geolocator/geolocator.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import '../features/nearby_shops/services/location_service.dart';
import '../features/nearby_shops/widgets/shop_map_view.dart';
import '../models/store_item.dart';
import '../models/product_item.dart';
import '../features/nearby_shops/services/shop_routing.dart';
import '../services/shop_api_service.dart';
import '../widgets/customer_action.dart';
import '../services/shop_service.dart';
import '../theme/app_colors.dart';

class MapScreen extends StatefulWidget {
  final String currentLocation;
  final Function(StoreItem) onSelectStore;
  final VoidCallback onOpenScanner;
  final LocationService locationService;
  final DeviceLocation? preferredLocation;
  final Future<List<StoreItem>> Function()? loadShops;
  final Future<ShopRoute> Function(LatLng, LatLng, TravelMode)? loadRoute;
  final Future<List<ProductItem>> Function(String)? loadProducts;

  const MapScreen({
    super.key,
    required this.currentLocation,
    required this.onSelectStore,
    required this.onOpenScanner,
    this.locationService = const GeolocatorLocationService(),
    this.loadShops,
    this.loadRoute,
    this.loadProducts,
    this.preferredLocation,
  });

  @override
  State<MapScreen> createState() => _MapScreenState();
}

class _MapScreenState extends State<MapScreen>
    with SingleTickerProviderStateMixin {
  static const _shopCacheDuration = Duration(minutes: 2);
  static List<StoreItem>? _cachedShops;
  static DateTime? _shopsCachedAt;

  final _searchController = TextEditingController();
  final _searchFocusNode = FocusNode();
  final MapController _mapController = MapController();
  late final AnimationController _cameraAnimation = AnimationController(
      vsync: this, duration: const Duration(milliseconds: 300));
  VoidCallback? _cameraFrame;
  List<StoreItem> _shops = const [];
  StoreItem? _selectedShop;
  String _selectedCategory = 'All';
  DeviceLocation? _deviceLocation;
  String? _shopError;
  String? _locationMessage;
  bool _isLoadingShops = true;
  bool _isShowingCachedShops = false;
  bool _isLoadingLocation = false;
  bool _isMapReady = false;
  bool _showList = false;
  String _searchQuery = '';
  LocationAccessStatus? _locationStatus;

  final _routing = ShopRouting();
  TravelMode _mode = TravelMode.drive;
  ShopRoute? _route;
  String? _routeError;
  bool _routingNow = false;
  int _routeRequest = 0;
  bool _manualLocation = false;
  bool _tileError = false;
  LatLngBounds? _searchBounds;
  double? _radiusKm;
  double _zoom = 13;
  Set<String>? _productShops;
  bool _searchingProducts = false;
  int _productRequest = 0;
  bool _noProductSearch = false;

  LatLng? get _origin => _deviceLocation == null
      ? null
      : LatLng(_deviceLocation!.latitude, _deviceLocation!.longitude);

  bool get _usesSharedShopCache => widget.loadShops == null;

  List<String> get _categories => ShopService.categoriesFor(_shops);

  List<StoreItem> get _filteredShops {
    final query = _searchQuery.trim().toLowerCase();
    final shops = ShopService.filterStores(
      stores: _shops,
      query: _productShops == null ? query : '',
      category: _selectedCategory,
    );
    shops.removeWhere((shop) {
      if (_productShops != null && !_productShops!.contains(shop.id)) {
        return true;
      }
      if (_searchBounds != null &&
          (!hasValidCoordinates(shop) ||
              !_searchBounds!.contains(LatLng(shop.lat!, shop.lng!)))) {
        return true;
      }
      return _radiusKm != null &&
          _origin != null &&
          _distanceInMeters(shop) > _radiusKm! * 1000;
    });
    if (_deviceLocation == null) return shops;
    return [...shops]..sort(
        (a, b) => _distanceInMeters(a).compareTo(_distanceInMeters(b)),
      );
  }

  List<StoreItem> get _mappedShops =>
      _filteredShops.where(hasValidCoordinates).toList(growable: false);

  @override
  void initState() {
    super.initState();
    _deviceLocation = widget.preferredLocation;
    final cachedShops = _cachedShops;
    final cachedAt = _shopsCachedAt;
    if (_usesSharedShopCache && cachedShops != null && cachedAt != null) {
      _shops = cachedShops;
      _isShowingCachedShops = true;
      _isLoadingShops = false;
      if (DateTime.now().difference(cachedAt) >= _shopCacheDuration) {
        _loadShops();
      }
    } else {
      _loadShops();
    }
  }

  @override
  void didUpdateWidget(covariant MapScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.preferredLocation != widget.preferredLocation) {
      _clearRoute();
      _deviceLocation = widget.preferredLocation;
      if (_deviceLocation != null && _isMapReady) {
        _mapController.move(
            LatLng(_deviceLocation!.latitude, _deviceLocation!.longitude), 13);
      }
    }
  }

  @override
  void dispose() {
    _searchController.dispose();
    _searchFocusNode.dispose();
    _cameraAnimation.dispose();
    _mapController.dispose();
    _routing.close();
    super.dispose();
  }

  Future<void> _loadShops() async {
    setState(() {
      _isLoadingShops = true;
      _shopError = null;
    });
    try {
      final shops = await (widget.loadShops ?? ShopService.fetchShops)();
      if (!mounted) return;
      setState(() {
        _shops = shops;
        _isLoadingShops = false;
        _isShowingCachedShops = false;
        if (_usesSharedShopCache) {
          _cachedShops = shops;
          _shopsCachedAt = DateTime.now();
        }
        if (_selectedShop != null &&
            !shops.any((shop) => shop.id == _selectedShop!.id)) {
          _clearRoute();
          _selectedShop = null;
        }
      });
      _moveCameraToAvailableShops();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _shopError = error.toString();
        _isLoadingShops = false;
        _isShowingCachedShops = _shops.isNotEmpty;
      });
    }
  }

  Future<bool> _confirmLocationUse() async {
    return await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Find shops near you'),
            content: const Text(
              'Your location helps center the map and sort nearby shops. '
              'You can still browse the shop list without sharing your location.',
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Not now'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Continue'),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _requestLocationWithRationale() async {
    final shouldContinue = await _confirmLocationUse();
    if (shouldContinue && mounted) {
      await _requestLocation();
    }
  }

  Future<void> _requestLocation() async {
    setState(() {
      _isLoadingLocation = true;
      _locationMessage = null;
    });
    try {
      final result = await widget.locationService.getCurrentLocation();
      if (!mounted) return;
      setState(() {
        _isLoadingLocation = false;
        _locationStatus = result.status;
        if (result.location != null) {
          _clearRoute();
          _searchBounds = null;
          _deviceLocation = result.location;
          _manualLocation = false;
        }
        _locationMessage = _messageForLocationStatus(result.status);
      });
      if (result.location case final location?) {
        if (_isMapReady) {
          _mapController.move(
            LatLng(location.latitude, location.longitude),
            14,
          );
        }
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isLoadingLocation = false;
        _locationStatus = LocationAccessStatus.unavailable;
        _locationMessage =
            'Could not get your location. You can still browse shops.';
      });
    }
  }

  Future<void> _openLocationSettings() async {
    final opened = await widget.locationService.openAppSettings();
    if (!opened && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not open app settings.')),
      );
    }
  }

  String? _messageForLocationStatus(LocationAccessStatus status) {
    return switch (status) {
      LocationAccessStatus.granted => null,
      LocationAccessStatus.denied =>
        'Location permission was denied. You can still browse all shops.',
      LocationAccessStatus.permanentlyDenied =>
        'Location permission is off. Enable it in app settings to center the map.',
      LocationAccessStatus.serviceDisabled =>
        'Turn on your device location to find nearby shops.',
      LocationAccessStatus.unavailable =>
        'Location is unavailable. You can still browse all shops.',
    };
  }

  double _distanceInMeters(StoreItem shop) {
    final location = _deviceLocation;
    if (location == null || !hasValidCoordinates(shop)) {
      return double.infinity;
    }
    return Geolocator.distanceBetween(
      location.latitude,
      location.longitude,
      shop.lat!,
      shop.lng!,
    );
  }

  String _displayDistance(StoreItem shop) {
    if (_deviceLocation != null && hasValidCoordinates(shop)) {
      final meters = _distanceInMeters(shop);
      return meters < 1000
          ? '${meters.round()} m straight-line'
          : '${(meters / 1000).toStringAsFixed(1)} km straight-line';
    }
    return '';
  }

  void _onMapReady() {
    setState(() {
      _isMapReady = true;
      _zoom = _mapController.camera.zoom;
    });
    final location = _deviceLocation;
    if (location != null) {
      _mapController.move(
        LatLng(location.latitude, location.longitude),
        14,
      );
      return;
    }
    _moveCameraToAvailableShops();
  }

  void _moveCameraToAvailableShops() {
    if (!_isMapReady || _deviceLocation != null || _mappedShops.isEmpty) {
      return;
    }
    final firstShop = _mappedShops.first;
    _mapController.move(
      LatLng(firstShop.lat!, firstShop.lng!),
      12,
    );
  }

  void _selectShop(StoreItem shop) {
    setState(() {
      _clearRoute();
      _selectedShop = shop;
    });
    if (_isMapReady && hasValidCoordinates(shop)) {
      _animateCamera(LatLng(shop.lat!, shop.lng!), 15);
    }
  }

  void _setSearchQuery(String query) {
    setState(() {
      _searchQuery = query;
      _productRequest++;
      _searchingProducts = false;
      _noProductSearch = false;
      _productShops = null;
      if (_selectedShop != null &&
          !ShopService.filterStores(
            stores: [_selectedShop!],
            query: query,
          ).isNotEmpty) {
        _clearRoute();
        _selectedShop = null;
      }
    });
  }

  void _clearRoute() {
    _routeRequest++;
    _route = null;
    _routeError = null;
    _routingNow = false;
  }

  Future<void> _showRoute(TravelMode mode) async {
    final origin = _origin;
    final shop = _selectedShop;
    final request = ++_routeRequest;
    setState(() {
      _mode = mode;
      _route = null;
      _routeError = origin == null
          ? 'Use your current location or choose a starting point on the map.'
          : null;
      _routingNow = origin != null;
    });
    if (origin == null || shop == null || !hasValidCoordinates(shop)) return;
    final destination = LatLng(shop.lat!, shop.lng!);
    try {
      final route = await (widget.loadRoute ?? _routing.directions)(
          origin, destination, mode);
      if (!mounted || request != _routeRequest) return;
      setState(() {
        _route = route;
        _routingNow = false;
      });
      if (_isMapReady) {
        _cameraAnimation.stop();
        _mapController.fitCamera(CameraFit.coordinates(
          coordinates: [
            origin,
            destination,
            ...route.lines.expand((line) => line)
          ],
          padding: const EdgeInsets.fromLTRB(36, 80, 72, 190),
        ));
      }
    } on RoutingException catch (error) {
      if (!mounted || request != _routeRequest) return;
      setState(() {
        _routeError = error.message;
        _routingNow = false;
      });
    }
  }

  Future<void> _findProducts() async {
    final query = _searchQuery.trim();
    if (query.isEmpty || _searchingProducts) return;
    final request = ++_productRequest;
    setState(() => _searchingProducts = true);
    final api = ShopApiService();
    try {
      final products = await api.searchProducts(query);
      if (!mounted || request != _productRequest) return;
      setState(() {
        _productShops =
            products.where((p) => p.inStock).map((p) => p.storeId).toSet();
        _selectedShop = null;
        _clearRoute();
      });
    } catch (_) {
      if (!mounted || request != _productRequest) return;
      setState(() => _noProductSearch = true);
    } finally {
      api.close();
      if (mounted && request == _productRequest) {
        setState(() => _searchingProducts = false);
      }
    }
  }

  void _chooseOrigin(LatLng point) {
    if (!_manualLocation) return;
    setState(() {
      _clearRoute();
      _searchBounds = null;
      _deviceLocation =
          DeviceLocation(latitude: point.latitude, longitude: point.longitude);
      _manualLocation = false;
      _locationMessage = null;
    });
  }

  Future<void> _openNavigation(StoreItem shop) async {
    try {
      if (await launchUrl(
          shopNavigationUrl(LatLng(shop.lat!, shop.lng!), _mode,
              origin: _origin),
          mode: LaunchMode.externalApplication)) {
        return;
      }
    } catch (_) {
      // Use the same message when the platform cannot open an external URL.
    }
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not open Google Maps.')),
      );
    }
  }

  void _showDetails(StoreItem shop) {
    final products =
        (widget.loadProducts ?? ShopService.fetchProductsForShop)(shop.id);
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (sheetContext) => DraggableScrollableSheet(
        expand: false,
        minChildSize: .28,
        initialChildSize: .6,
        maxChildSize: .9,
        builder: (_, controller) => ListView(
          controller: controller,
          padding: const EdgeInsets.fromLTRB(24, 0, 24, 32),
          children: [
            Text(shop.name, style: Theme.of(context).textTheme.headlineSmall),
            if (shop.category.isNotEmpty) Text(shop.category),
            if (shop.address.isNotEmpty) Text(shop.address),
            if (shop.hours.trim().isNotEmpty) Text('Hours: ${shop.hours}'),
            if (_displayDistance(shop).isNotEmpty) Text(_displayDistance(shop)),
            if (_route case final route?) Text(_routeSummary(route)),
            FutureBuilder<List<ProductItem>>(
              future: products,
              builder: (_, snapshot) {
                if (snapshot.hasError) {
                  return const Text('Product availability unavailable.');
                }
                if (!snapshot.hasData) {
                  return const Text('Checking product availability?');
                }
                final count = snapshot.data!.where((p) => p.inStock).length;
                return Text('$count listed products in stock');
              },
            ),
            const SizedBox(height: 16),
            Wrap(spacing: 8, runSpacing: 8, children: [
              FilledButton.icon(
                icon: const Icon(Icons.directions_outlined),
                label: const Text('Directions'),
                onPressed: () {
                  Navigator.pop(sheetContext);
                  _showRoute(_mode);
                },
              ),
              OutlinedButton(
                onPressed: () => _openNavigation(shop),
                child: const Text('Start Navigation'),
              ),
              OutlinedButton(
                onPressed: () {
                  Navigator.pop(sheetContext);
                  widget.onSelectStore(shop);
                },
                child: const Text('View Products'),
              ),
              OutlinedButton(
                onPressed: () => performCustomerAction(sheetContext,
                    resource: 'followed-shops',
                    id: shop.id,
                    shopId: shop.id,
                    tab: 1),
                child: const Text('Save Shop'),
              ),
              OutlinedButton(
                onPressed: () async {
                  final uri = Uri.https('www.google.com', '/maps/search/', {
                    'api': '1',
                    'query': '${shop.lat},${shop.lng}',
                  });
                  await Clipboard.setData(ClipboardData(text: uri.toString()));
                  if (sheetContext.mounted) {
                    ScaffoldMessenger.of(sheetContext).showSnackBar(
                      const SnackBar(
                          content: Text('Shop location link copied.')),
                    );
                  }
                },
                child: const Text('Share Location'),
              ),
            ]),
          ],
        ),
      ),
    );
  }

  String _routeSummary(ShopRoute route) {
    final distance = route.metres < 1000
        ? '${route.metres.round()} m'
        : '${(route.metres / 1000).toStringAsFixed(1)} km';
    final minutes = (route.seconds / 60).ceil();
    final duration = minutes < 60
        ? '$minutes min'
        : '${minutes ~/ 60} h ${minutes % 60} min';
    return '$distance by road / about $duration';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Scaffold(
      backgroundColor: theme.scaffoldBackgroundColor,
      appBar: AppBar(
        title: const Text(
          'Nearby Shops',
          style: TextStyle(fontWeight: FontWeight.bold),
        ),
        actions: [
          PopupMenuButton<double>(
            tooltip: 'Search radius',
            enabled: _origin != null,
            onSelected: (radius) => setState(() {
              _radiusKm = radius == 0 ? null : radius;
              _selectedShop = null;
              _clearRoute();
            }),
            itemBuilder: (_) => [
              for (final radius in [0.0, 1.0, 3.0, 5.0, 10.0])
                CheckedPopupMenuItem(
                  value: radius,
                  checked: (_radiusKm ?? 0) == radius,
                  child: Text(radius == 0
                      ? 'Any distance'
                      : 'Within ${radius.toInt()} km'),
                ),
            ],
            icon: const Icon(Icons.tune),
          ),
          IconButton(
            tooltip: _showList ? 'Show map' : 'Show list',
            onPressed: () => setState(() {
              _cameraAnimation.stop();
              _isMapReady = false;
              _showList = !_showList;
            }),
            icon: Icon(_showList ? Icons.map_outlined : Icons.list_rounded),
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: Column(
              children: [
                TextField(
                  controller: _searchController,
                  focusNode: _searchFocusNode,
                  onChanged: _setSearchQuery,
                  textInputAction: TextInputAction.search,
                  decoration: InputDecoration(
                    hintText: 'Search shops',
                    prefixIcon: const Icon(Icons.search_rounded),
                    suffixIcon: _searchQuery.isEmpty
                        ? null
                        : IconButton(
                            tooltip: 'Clear search',
                            onPressed: () {
                              _searchController.clear();
                              _setSearchQuery('');
                            },
                            icon: const Icon(Icons.close_rounded),
                          ),
                    filled: true,
                    fillColor: theme.colorScheme.surface,
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(18),
                      borderSide:
                          BorderSide(color: theme.colorScheme.outlineVariant),
                    ),
                    enabledBorder: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(18),
                      borderSide:
                          BorderSide(color: theme.colorScheme.outlineVariant),
                    ),
                  ),
                ),
                if (_searchQuery.trim().isNotEmpty)
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton.icon(
                      onPressed: _searchingProducts ? null : _findProducts,
                      icon: const Icon(Icons.inventory_2_outlined),
                      label: Text(_searchingProducts
                          ? 'Searching products...'
                          : _productShops != null
                              ? 'Showing shops with matching products'
                              : 'Find shops with this product'),
                    ),
                  ),
                if (_noProductSearch)
                  const Text('Could not search products. Try again.'),
                const SizedBox(height: 8),
                SizedBox(
                  height: 36,
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    itemCount: _categories.length,
                    separatorBuilder: (_, __) => const SizedBox(width: 6),
                    itemBuilder: (context, index) {
                      final category = _categories[index];
                      final isSelected = category == _selectedCategory;
                      return ChoiceChip(
                        label: Text(category),
                        selected: isSelected,
                        onSelected: (_) {
                          setState(() {
                            _selectedCategory = category;
                            if (_selectedShop != null &&
                                !ShopService.filterStores(
                                  stores: [_selectedShop!],
                                  category: category,
                                ).isNotEmpty) {
                              _clearRoute();
                              _selectedShop = null;
                            }
                          });
                        },
                      );
                    },
                  ),
                ),
              ],
            ),
          ),
          if (_locationMessage != null)
            _LocationStatusBanner(
              message: _locationMessage!,
              showSettings:
                  _locationStatus == LocationAccessStatus.permanentlyDenied,
              onOpenSettings: _openLocationSettings,
            ),
          if (_shopError != null)
            MaterialBanner(
              content: Text(
                _isShowingCachedShops
                    ? 'Could not connect to ShopGenie. Showing previously loaded shops.'
                    : 'Could not connect to ShopGenie. Retry to load shops.',
              ),
              leading: const Icon(Icons.wifi_off_rounded),
              actions: [
                TextButton(
                  onPressed: _isLoadingShops ? null : _loadShops,
                  child: const Text('Retry'),
                ),
              ],
            ),
          if (_isShowingCachedShops && _shopError == null)
            MaterialBanner(
              content: const Text('Showing recently loaded shops.'),
              leading: const Icon(Icons.cloud_done_outlined),
              actions: [
                TextButton(
                  onPressed: _isLoadingShops ? null : _loadShops,
                  child: const Text('Refresh'),
                ),
              ],
            ),
          Expanded(
            child: _showList ? _buildShopList() : _buildMapArea(),
          ),
        ],
      ),
    );
  }

  Widget _buildMapArea() {
    final hasInitialPosition =
        _deviceLocation != null || _mappedShops.isNotEmpty;
    final initialTarget = _deviceLocation != null
        ? LatLng(_deviceLocation!.latitude, _deviceLocation!.longitude)
        : _mappedShops.isNotEmpty
            ? LatLng(_mappedShops.first.lat!, _mappedShops.first.lng!)
            : const LatLng(0, 0);
    final markers = _buildMarkers();
    final origin = _origin;
    final accuracy = _deviceLocation?.accuracyMetres;
    return Stack(
      children: [
        Positioned.fill(
          child: ShopMapView(
            key: const ValueKey('shopgenie-openstreetmap'),
            controller: _mapController,
            initialTarget: initialTarget,
            initialZoom: hasInitialPosition ? 13 : 2,
            markers: markers,
            onMapReady: _onMapReady,
            onTap: _chooseOrigin,
            onTileError: () {
              if (mounted && !_tileError) setState(() => _tileError = true);
            },
            onPositionChanged: (camera, gesture) {
              if (gesture) _cameraAnimation.stop();
              if (camera.zoom.floor() != _zoom.floor()) {
                setState(() => _zoom = camera.zoom);
              }
            },
            accuracy: origin != null &&
                    accuracy != null &&
                    accuracy.isFinite &&
                    accuracy > 0
                ? CircleMarker(
                    point: origin,
                    radius: accuracy,
                    useRadiusInMeter: true,
                    color: Colors.blue.withValues(alpha: .15),
                    borderColor: Colors.blue.withValues(alpha: .45),
                    borderStrokeWidth: 1)
                : null,
            route: _route?.lines ?? const [],
          ),
        ),
        Align(
          alignment: Alignment.topCenter,
          child: Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Row(mainAxisSize: MainAxisSize.min, children: [
              FilledButton.tonalIcon(
                icon: const Icon(Icons.search),
                label: const Text('Search this area'),
                onPressed: _isMapReady
                    ? () => setState(() {
                          _searchBounds = _mapController.camera.visibleBounds;
                          _selectedShop = null;
                          _clearRoute();
                        })
                    : null,
              ),
              if (_searchBounds != null)
                IconButton.filledTonal(
                  tooltip: 'Clear area filter',
                  onPressed: () => setState(() => _searchBounds = null),
                  icon: const Icon(Icons.close),
                ),
            ]),
          ),
        ),
        if (_isLoadingShops)
          const Positioned(top: 55, left: 12, child: _MapLoadingIndicator()),
        if (_manualLocation ||
            _tileError ||
            _mappedShops.isEmpty && !_isLoadingShops)
          Positioned(
            top: 60,
            left: 12,
            right: 64,
            child: _MapNotice(
              icon: _manualLocation ? Icons.place_outlined : Icons.info_outline,
              message: _manualLocation
                  ? 'Tap the map to choose your starting point.'
                  : _tileError
                      ? 'Some map tiles could not load. You can still use the shop list.'
                      : _filteredShops.isNotEmpty
                          ? 'These shops do not have map coordinates.'
                          : 'No nearby shops match your filters.',
              actionLabel: _manualLocation ? 'Cancel' : 'View list',
              onAction: () => setState(() {
                if (_manualLocation) {
                  _manualLocation = false;
                } else {
                  _cameraAnimation.stop();
                  _isMapReady = false;
                  _showList = true;
                }
              }),
            ),
          ),
        Positioned(
          right: 8,
          top: 58,
          child: Material(
            elevation: 2,
            borderRadius: BorderRadius.circular(16),
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              IconButton(
                  tooltip: 'Zoom in',
                  onPressed: () => _changeZoom(1),
                  icon: const Icon(Icons.add)),
              IconButton(
                  tooltip: 'Zoom out',
                  onPressed: () => _changeZoom(-1),
                  icon: const Icon(Icons.remove)),
              IconButton(
                tooltip: 'Use my current location',
                onPressed:
                    _isLoadingLocation ? null : _requestLocationWithRationale,
                icon: _isLoadingLocation
                    ? const SizedBox.square(
                        dimension: 18,
                        child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.my_location),
              ),
              IconButton(
                tooltip: 'Recenter on starting point',
                onPressed: origin == null
                    ? null
                    : () => _mapController.move(origin, 14),
                icon: const Icon(Icons.center_focus_strong),
              ),
              IconButton(
                tooltip: 'Choose starting point on map',
                onPressed: () =>
                    setState(() => _manualLocation = !_manualLocation),
                icon: const Icon(Icons.add_location_alt_outlined),
              ),
            ]),
          ),
        ),
        if (origin != null && _selectedShop == null)
          Positioned(
            left: 12,
            bottom: 26,
            child: Chip(
                label: Text(
                    accuracy != null && accuracy.isFinite && accuracy > 0
                        ? 'Device accuracy +/-${accuracy.round()} m'
                        : 'Selected starting point')),
          ),
        if (_selectedShop case final shop?)
          Positioned(
            left: 8,
            right: 8,
            bottom: 22,
            child: Card(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(14, 3, 8, 7),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Row(children: [
                      Expanded(
                          child: Text(shop.name,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: Theme.of(context).textTheme.titleMedium)),
                      IconButton(
                        tooltip: _route == null &&
                                _routeError == null &&
                                !_routingNow
                            ? 'Close shop'
                            : 'Close route',
                        icon: const Icon(Icons.close),
                        onPressed: () => setState(() {
                          if (_route == null &&
                              _routeError == null &&
                              !_routingNow) {
                            _selectedShop = null;
                          }
                          _clearRoute();
                        }),
                      ),
                    ]),
                    if (_route case final route?)
                      Text('${_routeSummary(route)} / Geoapify')
                    else if (_displayDistance(shop).isNotEmpty)
                      Text(_displayDistance(shop)),
                    if (_routingNow) const LinearProgressIndicator(),
                    if (_routeError case final error?) Text(error),
                    Wrap(spacing: 8, children: [
                      if (_route == null)
                        FilledButton(
                          onPressed:
                              _routingNow ? null : () => _showRoute(_mode),
                          child: const Text('Directions'),
                        ),
                      if (_route != null || _routeError != null || _routingNow)
                        DropdownButton<TravelMode>(
                          value: _mode,
                          onChanged: _routingNow
                              ? null
                              : (mode) {
                                  if (mode != null) _showRoute(mode);
                                },
                          items: [
                            for (final mode in TravelMode.values)
                              DropdownMenuItem(
                                  value: mode, child: Text(mode.label))
                          ],
                        ),
                      TextButton(
                          onPressed: () => _showDetails(shop),
                          child: const Text('Shop details')),
                      if (_route != null || _routeError != null)
                        TextButton(
                            onPressed: () => _openNavigation(shop),
                            child: const Text('Start Navigation')),
                    ]),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }

  void _changeZoom(double delta) {
    if (!_isMapReady) return;
    final camera = _mapController.camera;
    _animateCamera(
        camera.center, (camera.zoom + delta).clamp(2, 19).toDouble());
  }

  void _animateCamera(LatLng target, double zoom) {
    if (!_isMapReady) return;
    _cameraAnimation.stop();
    if (_cameraFrame case final previous?) {
      _cameraAnimation.removeListener(previous);
    }
    final camera = _mapController.camera;
    final latitude = Tween(begin: camera.center.latitude, end: target.latitude);
    final longitude =
        Tween(begin: camera.center.longitude, end: target.longitude);
    final scale = Tween(begin: camera.zoom, end: zoom);
    void move() {
      if (!_isMapReady) return;
      final t = Curves.easeOutCubic.transform(_cameraAnimation.value);
      _mapController.move(LatLng(latitude.transform(t), longitude.transform(t)),
          scale.transform(t));
    }

    _cameraFrame = move;
    _cameraAnimation.addListener(move);
    _cameraAnimation.forward(from: 0);
  }

  List<Marker> _buildMarkers() {
    final groups = <(int, int), List<StoreItem>>{};
    final individual = <StoreItem>[];
    final markers = <Marker>[];
    final grid = 360 / (1 << _zoom.floor().clamp(2, 19)) / 5;
    final shops = _mappedShops;
    for (final shop in shops) {
      if (shop.id == _selectedShop?.id || shops.length < 15 || _zoom >= 17) {
        individual.add(shop);
      } else {
        groups.putIfAbsent(
            ((shop.lat! / grid).floor(), (shop.lng! / grid).floor()),
            () => []).add(shop);
      }
    }
    for (final group in groups.values) {
      if (group.length == 1) {
        individual.add(group.single);
        continue;
      }
      final point = LatLng(
        group.fold<double>(0, (sum, shop) => sum + shop.lat!) / group.length,
        group.fold<double>(0, (sum, shop) => sum + shop.lng!) / group.length,
      );
      markers.add(Marker(
        point: point,
        width: 44,
        height: 44,
        child: Tooltip(
          message: '${group.length} shops. Zoom in.',
          child: FloatingActionButton.small(
            heroTag: null,
            onPressed: () =>
                _mapController.move(point, (_zoom + 2).clamp(2, 19).toDouble()),
            child: Text('${group.length}'),
          ),
        ),
      ));
    }
    markers.addAll(buildShopMarkers(individual,
        onShopSelected: _selectShop, selectedId: _selectedShop?.id));
    if (_origin case final origin?) {
      markers.add(Marker(
        point: origin,
        width: 26,
        height: 26,
        child: Tooltip(
          message: _deviceLocation?.accuracyMetres == null
              ? 'Starting point'
              : 'Your location',
          child: const Icon(Icons.circle,
              size: 20,
              color: Colors.blue,
              shadows: [Shadow(color: Colors.white, blurRadius: 4)]),
        ),
      ));
    }
    return markers;
  }

  Widget _buildShopList() {
    if (_isLoadingShops && _shops.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_shops.isEmpty) {
      return _ShopListEmptyState(
        message: _shopError == null
            ? 'There are no registered shops to show yet.'
            : 'Could not load shops. Check your connection and try again.',
        onRetry: _shopError == null ? null : _loadShops,
      );
    }

    final shops = _mappedShops;
    if (shops.isEmpty) {
      return const _ShopListEmptyState(
        message: 'No shops with map locations match your search.',
      );
    }

    return RefreshIndicator(
      onRefresh: _loadShops,
      child: ListView.separated(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
        itemCount: shops.length,
        separatorBuilder: (_, __) => const SizedBox(height: 10),
        itemBuilder: (context, index) {
          final shop = shops[index];
          final distance = _displayDistance(shop);
          return Card(
            margin: EdgeInsets.zero,
            child: ListTile(
              contentPadding:
                  const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
              leading: CircleAvatar(
                backgroundColor: AppColors.genieTeal.withValues(alpha: 0.12),
                child: Text(shop.emoji, style: const TextStyle(fontSize: 22)),
              ),
              title: Text(
                shop.name,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(
                  [
                    if (shop.category.isNotEmpty) shop.category,
                    if (shop.address.isNotEmpty) shop.address,
                    if (distance.isNotEmpty) distance,
                    if (!hasValidCoordinates(shop)) 'Map location unavailable',
                  ].join(' · '),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              trailing: const Icon(Icons.chevron_right_rounded),
              onTap: () {
                widget.onSelectStore(shop);
              },
            ),
          );
        },
      ),
    );
  }
}

class _LocationStatusBanner extends StatelessWidget {
  const _LocationStatusBanner({
    required this.message,
    required this.showSettings,
    required this.onOpenSettings,
  });

  final String message;
  final bool showSettings;
  final VoidCallback onOpenSettings;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.fromLTRB(16, 0, 16, 8),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          const Icon(Icons.location_on_outlined, size: 18),
          const SizedBox(width: 8),
          Expanded(child: Text(message, style: const TextStyle(fontSize: 12))),
          if (showSettings)
            TextButton(
              onPressed: onOpenSettings,
              child: const Text('Settings'),
            ),
        ],
      ),
    );
  }
}

class _MapLoadingIndicator extends StatelessWidget {
  const _MapLoadingIndicator();

  @override
  Widget build(BuildContext context) {
    return Material(
      elevation: 3,
      borderRadius: BorderRadius.circular(20),
      child: const Padding(
        padding: EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            SizedBox(
              width: 16,
              height: 16,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            SizedBox(width: 8),
            Text('Loading shops', style: TextStyle(fontSize: 12)),
          ],
        ),
      ),
    );
  }
}

class _MapNotice extends StatelessWidget {
  const _MapNotice({
    required this.icon,
    required this.message,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String message;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    return Material(
      elevation: 3,
      borderRadius: BorderRadius.circular(16),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
        child: Row(
          children: [
            Icon(icon, color: AppColors.genieTeal),
            const SizedBox(width: 10),
            Expanded(
                child: Text(message, style: const TextStyle(fontSize: 12))),
            if (actionLabel != null)
              TextButton(onPressed: onAction, child: Text(actionLabel!)),
          ],
        ),
      ),
    );
  }
}

class _ShopListEmptyState extends StatelessWidget {
  const _ShopListEmptyState({
    required this.message,
    this.onRetry,
  });

  final String message;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(
              Icons.store_mall_directory_outlined,
              size: 48,
              color: AppColors.genieTeal,
            ),
            const SizedBox(height: 12),
            Text(message, textAlign: TextAlign.center),
            if (onRetry != null) ...[
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: onRetry,
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('Retry'),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
