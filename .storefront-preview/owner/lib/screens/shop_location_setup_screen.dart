import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
// Supplied by the existing Supabase Flutter integration.
// ignore: depend_on_referenced_packages
import 'package:url_launcher/url_launcher.dart';

import '../services/auth_service.dart';
import '../services/location_helper.dart';
import '../services/shop_geocoding.dart';

class ShopLocationSetupScreen extends StatefulWidget {
  const ShopLocationSetupScreen({super.key, this.shop, this.geocoding});

  final Map<String, dynamic>? shop;
  final ShopGeocoding? geocoding;

  @override
  State<ShopLocationSetupScreen> createState() =>
      _ShopLocationSetupScreenState();
}

class _ShopLocationSetupScreenState extends State<ShopLocationSetupScreen> {
  static const _start = LatLng(20.59, 78.96);
  final _map = MapController();
  final _search = TextEditingController();
  final _address = TextEditingController();
  final _building = TextEditingController();
  final _landmark = TextEditingController();
  final _form = GlobalKey<FormState>();
  late final _geocoding = widget.geocoding ?? ShopGeocoding();

  LatLng? _point;
  LatLng? _initialPoint;
  String? _pincode;
  double? _accuracy;
  Timer? _reverseDelay;
  int _selection = 0;
  bool _locating = false;
  bool _searching = false;
  bool _resolving = false;
  bool _saving = false;
  bool _tilesUnavailable = false;
  String? _searchMessage;
  String? _locationMessage;
  String? _addressMessage;
  List<ShopAddress> _results = [];

  @override
  void initState() {
    super.initState();
    final shop = widget.shop;
    if (shop == null) return;
    _address.text = shop['address']?.toString() ?? '';
    if (LocationHelper.isValidPair(shop['latitude'], shop['longitude'])) {
      _point = _initialPoint = LatLng(
        double.parse(shop['latitude'].toString()),
        double.parse(shop['longitude'].toString()),
      );
    }
  }

  @override
  void dispose() {
    _reverseDelay?.cancel();
    _map.dispose();
    _search.dispose();
    _address.dispose();
    _building.dispose();
    _landmark.dispose();
    if (widget.geocoding == null) _geocoding.close();
    super.dispose();
  }

  bool _samePoint(LatLng? a, LatLng b) =>
      a != null &&
      (a.latitude - b.latitude).abs() < 0.00001 &&
      (a.longitude - b.longitude).abs() < 0.00001;

  void _select(LatLng point, {ShopAddress? address, double? accuracy}) {
    if (_saving ||
        !LocationHelper.isValidPair(point.latitude, point.longitude)) {
      return;
    }
    _reverseDelay?.cancel();
    final selection = ++_selection;
    setState(() {
      _point = point;
      _accuracy = accuracy;
      _pincode = address?.pincode;
      _address.text = address?.label ?? '';
      _addressMessage = null;
      _resolving = address == null;
    });
    if (address == null) {
      _reverseDelay = Timer(const Duration(milliseconds: 900), () {
        unawaited(_resolveAddress(point, selection));
      });
    }
  }

  Future<void> _resolveAddress(LatLng point, int selection) async {
    ShopAddress? address;
    String? message;
    try {
      address = await _geocoding.reverse(point);
      if (address == null)
        message = 'No address found. Enter the address for this pin.';
    } on ShopGeocodingUnavailable catch (error) {
      message = error.message;
    }
    if (!mounted || selection != _selection) return;
    setState(() {
      _address.text = address?.label ?? '';
      _pincode = address?.pincode;
      _addressMessage = message;
      _resolving = false;
    });
  }

  Future<void> _searchAddress() async {
    final query = _search.text.trim();
    if (query.isEmpty || _searching || _saving) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _searching = true;
      _results = [];
      _searchMessage = null;
    });
    try {
      final results = await _geocoding.search(query);
      if (!mounted || query != _search.text.trim()) return;
      setState(() {
        _results = results;
        if (results.isEmpty)
          _searchMessage = 'No matches. Try a nearby locality or PIN code.';
      });
    } on ShopGeocodingUnavailable catch (error) {
      if (mounted && query == _search.text.trim()) {
        setState(() => _searchMessage = error.message);
      }
    } finally {
      if (mounted) setState(() => _searching = false);
    }
  }

  Future<void> _useMyLocation() async {
    if (_locating || _saving) return;
    final selection = _selection;
    setState(() {
      _locating = true;
      _locationMessage = null;
    });
    final result = await LocationHelper.getCurrentLocation();
    if (!mounted) return;
    setState(() => _locating = false);
    if (selection != _selection || _saving) return;
    final lat = result.latitude;
    final lon = result.longitude;
    if (result.status != LocationStatus.success ||
        lat == null ||
        lon == null ||
        !LocationHelper.isValidPair(lat, lon)) {
      setState(() {
        _locationMessage =
            'Could not get your location. Search for your address or move the map.';
      });
      return;
    }
    final point = LatLng(lat, lon);
    _map.move(point, 17);
    _select(point, accuracy: result.accuracyMetres);
  }

  Future<void> _confirm() async {
    final point = _point;
    if (point == null ||
        _saving ||
        _resolving ||
        !_form.currentState!.validate()) return;
    final building = _building.text.trim();
    final landmark = _landmark.text.trim();
    final address = [
      if (building.isNotEmpty) building,
      _address.text.trim(),
      if (landmark.isNotEmpty) 'Near $landmark',
    ].join(', ');
    if (address.length > 500) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Shorten the address before confirming.')),
      );
      return;
    }
    setState(() => _saving = true);
    try {
      await AuthService().updateShopProfile({
        'latitude': point.latitude.toStringAsFixed(7),
        'longitude': point.longitude.toStringAsFixed(7),
        'address': address,
        if (_pincode != null || !_samePoint(_initialPoint, point))
          'pincode': _pincode ?? '',
        'show_location': true,
      });
      if (mounted) Navigator.pop(context, true);
    } catch (_) {
      if (!mounted) return;
      setState(() => _saving = false);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
            content: Text('Could not save the shop location. Try again.')),
      );
    }
  }

  void _zoom(double change) {
    final current = _map.camera;
    _map.move(current.center, (current.zoom + change).clamp(4.0, 19.0));
  }

  @override
  Widget build(BuildContext context) {
    final tileUrl = _geocoding.tileUrl;
    final mapReady = _geocoding.isConfigured;
    final primary = Theme.of(context).colorScheme.primary;
    return PopScope(
      canPop: false,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Set your shop location'),
          automaticallyImplyLeading: false,
        ),
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 900),
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      widget.shop?['name']?.toString() ?? 'Shop location',
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    const SizedBox(height: 4),
                    const Text(
                        'Place the pin at your shop entrance so customers can find you.'),
                    const SizedBox(height: 16),
                    if (!mapReady)
                      const Card(
                        child: Padding(
                          padding: EdgeInsets.all(16),
                          child: Text(
                              'The shop map is unavailable until a Geoapify key is configured.'),
                        ),
                      )
                    else ...[
                      TextField(
                        controller: _search,
                        enabled: !_saving,
                        textInputAction: TextInputAction.search,
                        onSubmitted: (_) => _searchAddress(),
                        onChanged: (_) => setState(() {
                          _results = [];
                          _searchMessage = null;
                        }),
                        decoration: InputDecoration(
                          labelText: 'Search address, locality or PIN code',
                          prefixIcon: const Icon(Icons.search),
                          suffixIcon: _searching
                              ? const Padding(
                                  padding: EdgeInsets.all(12),
                                  child: SizedBox.square(
                                    dimension: 20,
                                    child: CircularProgressIndicator(
                                        strokeWidth: 2),
                                  ),
                                )
                              : IconButton(
                                  tooltip: 'Search',
                                  onPressed: _saving ? null : _searchAddress,
                                  icon: const Icon(Icons.arrow_forward),
                                ),
                        ),
                      ),
                      if (_searchMessage != null) Text(_searchMessage!),
                      for (final result in _results)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: const Icon(Icons.place_outlined),
                          title: Text(result.label),
                          onTap: _saving
                              ? null
                              : () {
                                  setState(() => _results = []);
                                  _map.move(result.point, 17);
                                  _select(result.point, address: result);
                                },
                        ),
                      const SizedBox(height: 8),
                      OutlinedButton.icon(
                        onPressed: _locating || _saving ? null : _useMyLocation,
                        icon: _locating
                            ? const SizedBox.square(
                                dimension: 16,
                                child:
                                    CircularProgressIndicator(strokeWidth: 2),
                              )
                            : const Icon(Icons.my_location),
                        label: const Text('Use my current location'),
                      ),
                      if (_locationMessage != null) Text(_locationMessage!),
                      const SizedBox(height: 12),
                      SizedBox(
                        height:
                            MediaQuery.sizeOf(context).width < 600 ? 290 : 380,
                        child: ClipRRect(
                          borderRadius: BorderRadius.circular(12),
                          child: Stack(
                            children: [
                              FlutterMap(
                                mapController: _map,
                                options: MapOptions(
                                  initialCenter: _initialPoint ?? _start,
                                  initialZoom: _initialPoint == null ? 5 : 17,
                                  minZoom: 4,
                                  maxZoom: 19,
                                  interactionOptions: const InteractionOptions(
                                    flags: InteractiveFlag.all &
                                        ~InteractiveFlag.rotate,
                                  ),
                                  onPositionChanged: (camera, gesture) {
                                    if (gesture &&
                                        !_samePoint(_point, camera.center)) {
                                      _select(camera.center);
                                    }
                                  },
                                  onTap: (_, point) {
                                    if (_saving) return;
                                    _map.move(point, _map.camera.zoom);
                                    _select(point);
                                  },
                                ),
                                children: [
                                  if (tileUrl != null)
                                    TileLayer(
                                      urlTemplate: tileUrl,
                                      maxNativeZoom: 19,
                                      errorTileCallback:
                                          (tile, error, stackTrace) {
                                        if (mounted && !_tilesUnavailable) {
                                          setState(
                                              () => _tilesUnavailable = true);
                                        }
                                      },
                                    ),
                                ],
                              ),
                              Center(
                                child: IgnorePointer(
                                  child: Transform.translate(
                                    offset: const Offset(0, -23),
                                    child: Icon(Icons.location_pin,
                                        size: 46, color: primary),
                                  ),
                                ),
                              ),
                              Positioned(
                                top: 8,
                                right: 8,
                                child: Material(
                                  borderRadius: BorderRadius.circular(8),
                                  child: Column(
                                    children: [
                                      IconButton(
                                        tooltip: 'Zoom in',
                                        onPressed:
                                            _saving ? null : () => _zoom(1),
                                        icon: const Icon(Icons.add),
                                      ),
                                      IconButton(
                                        tooltip: 'Zoom out',
                                        onPressed:
                                            _saving ? null : () => _zoom(-1),
                                        icon: const Icon(Icons.remove),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                              Positioned(
                                right: 0,
                                bottom: 0,
                                child: Material(
                                  color: Theme.of(context).colorScheme.surface,
                                  child: Wrap(
                                    children: [
                                      _Attribution('Powered by Geoapify',
                                          'https://www.geoapify.com/'),
                                      _Attribution(
                                          '© OpenStreetMap contributors',
                                          'https://www.openstreetmap.org/copyright'),
                                    ],
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 6),
                      const Text(
                          'Move the map to put the pin on your shop entrance.'),
                      if (_tilesUnavailable)
                        const Text(
                            'Some map details could not load. Try zooming or search for the shop address.'),
                      if (_accuracy != null)
                        Text(
                            'Device accuracy: about ${_accuracy!.round()} m. Check the pin before confirming.'),
                    ],
                    const SizedBox(height: 16),
                    Form(
                      key: _form,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text('Selected address',
                              style: Theme.of(context).textTheme.titleMedium),
                          const SizedBox(height: 8),
                          if (_resolving) const LinearProgressIndicator(),
                          if (_addressMessage != null) Text(_addressMessage!),
                          if (_point == null)
                            const Text('Choose a location to see its address.')
                          else
                            TextFormField(
                              controller: _address,
                              enabled: !_saving && !_resolving,
                              validator: (value) => (value ?? '').trim().isEmpty
                                  ? 'Enter the address for the selected pin.'
                                  : null,
                              maxLines: 2,
                              decoration: const InputDecoration(
                                  labelText: 'Shop address'),
                            ),
                          const SizedBox(height: 12),
                          TextFormField(
                            controller: _building,
                            enabled: !_saving,
                            maxLength: 80,
                            decoration: const InputDecoration(
                                labelText: 'Shop or building number',
                                counterText: ''),
                          ),
                          const SizedBox(height: 12),
                          TextFormField(
                            controller: _landmark,
                            enabled: !_saving,
                            maxLength: 120,
                            decoration: const InputDecoration(
                                labelText: 'Nearby landmark (optional)',
                                counterText: ''),
                          ),
                          const SizedBox(height: 16),
                          FilledButton(
                            onPressed: !mapReady ||
                                    _point == null ||
                                    _resolving ||
                                    _saving
                                ? null
                                : _confirm,
                            child: Text(_saving
                                ? 'Saving location…'
                                : 'Confirm shop location'),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Attribution extends StatelessWidget {
  const _Attribution(this.label, this.url);

  final String label;
  final String url;

  @override
  Widget build(BuildContext context) => InkWell(
        onTap: () => launchUrl(Uri.parse(url)),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 4),
          child: Text(label, style: const TextStyle(fontSize: 10)),
        ),
      );
}
