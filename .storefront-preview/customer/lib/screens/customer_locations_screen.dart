import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import '../features/nearby_shops/services/location_service.dart';
import '../services/shop_service.dart';
import '../services/customer_geocoding.dart';

class CustomerLocationEditor extends StatefulWidget {
  const CustomerLocationEditor({super.key, this.location});

  final Map<String, dynamic>? location;

  @override
  State<CustomerLocationEditor> createState() => _CustomerLocationEditorState();
}

class _CustomerLocationEditorState extends State<CustomerLocationEditor> {
  final _map = MapController();
  final _geocoding = CustomerGeocoding();
  final _form = GlobalKey<FormState>();
  late final _label =
      TextEditingController(text: widget.location?['label'] as String? ?? '');
  late final _address =
      TextEditingController(text: widget.location?['address'] as String? ?? '');
  late String _kind = widget.location?['kind'] as String? ?? 'HOME';
  late LatLng? _pin = widget.location == null
      ? null
      : LatLng(
          double.parse(widget.location!['latitude'].toString()),
          double.parse(widget.location!['longitude'].toString()),
        );
  bool _working = false;
  String? _message;

  @override
  void dispose() {
    _map.dispose();
    _geocoding.close();
    _label.dispose();
    _address.dispose();
    super.dispose();
  }

  Future<void> _useLocation() async {
    setState(() => _working = true);
    try {
      final result =
          await const GeolocatorLocationService().getCurrentLocation();
      if (!mounted) return;
      final point = result.location;
      if (point == null) {
        setState(() => _message =
            'Location is unavailable. You can select a point on the map.');
        return;
      }
      final pin = LatLng(point.latitude, point.longitude);
      _select(pin);
      if (_geocoding.isConfigured) {
        final address = await _geocoding.reverse(pin);
        if (mounted && _pin == pin && address != null) {
          _address.text = address.label;
        }
      }
    } catch (_) {
      if (mounted)
        setState(() => _message =
            'Could not retrieve your location. Select a point on the map instead.');
    } finally {
      if (mounted) setState(() => _working = false);
    }
  }

  void _select(LatLng position) {
    setState(() {
      _pin = position;
      _message = null;
    });
    _map.move(position, 16);
  }

  Future<void> _findAddress() async {
    if (!_geocoding.isConfigured) {
      await _findKnownAddress();
      return;
    }
    final query = _address.text.trim();
    if (query.length < 3) return;
    setState(() => _working = true);
    try {
      final addresses = await _geocoding.search(query);
      if (!mounted) return;
      if (addresses.isEmpty) {
        setState(() => _message =
            'No matching addresses. You can select a point manually.');
        return;
      }
      final selected = await showDialog<CustomerAddress>(
        context: context,
        builder: (dialog) => SimpleDialog(
          title: const Text('Select an address'),
          children: [
            for (final address in addresses)
              ListTile(
                  title: Text(address.label),
                  onTap: () => Navigator.pop(dialog, address)),
          ],
        ),
      );
      if (!mounted || selected == null) return;
      _address.text = selected.label;
      _select(selected.point);
    } on CustomerGeocodingUnavailable catch (error) {
      if (mounted) setState(() => _message = error.message);
    } finally {
      if (mounted) setState(() => _working = false);
    }
  }

  Future<void> _findKnownAddress() async {
    final query = _address.text.trim().toLowerCase();
    if (query.isEmpty) return;
    setState(() => _working = true);
    try {
      final shops = await ShopService.fetchShops();
      if (!mounted) return;
      final matches = shops
          .where((s) =>
              s.lat != null &&
              s.lng != null &&
              '${s.name} ${s.address}'.toLowerCase().contains(query))
          .take(10)
          .toList();
      if (matches.isEmpty) {
        setState(() => _message =
            'No published shop address matches. Enter your address and select its point on the map.');
        return;
      }
      final result = await showDialog<int>(
        context: context,
        builder: (context) => SimpleDialog(
            title: const Text('Published shop addresses'),
            children: [
              for (var index = 0; index < matches.length; index++)
                ListTile(
                    title: Text(matches[index].name),
                    subtitle: Text(matches[index].address),
                    onTap: () => Navigator.pop(context, index)),
            ]),
      );
      if (!mounted || result == null) return;
      final shop = matches[result];
      _address.text = shop.address;
      _select(LatLng(shop.lat!, shop.lng!));
    } catch (_) {
      if (mounted)
        setState(() => _message =
            'Could not search shop addresses. Select a point on the map instead.');
    } finally {
      if (mounted) setState(() => _working = false);
    }
  }

  void _save() {
    final pin = _pin;
    if (!_form.currentState!.validate() || pin == null) {
      if (pin == null)
        setState(() => _message = 'Select a point on the map before saving.');
      return;
    }
    Navigator.pop(context, {
      'kind': _kind,
      'label': _label.text.trim(),
      'address': _address.text.trim(),
      'latitude': pin.latitude.toStringAsFixed(6),
      'longitude': pin.longitude.toStringAsFixed(6),
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(
            title: Text(widget.location == null
                ? 'Add saved location'
                : 'Edit saved location')),
        body: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 680),
            child: Form(
              key: _form,
              child: ListView(padding: const EdgeInsets.all(16), children: [
                DropdownButtonFormField<String>(
                  initialValue: _kind,
                  decoration: const InputDecoration(labelText: 'Location type'),
                  items: const [
                    DropdownMenuItem(value: 'HOME', child: Text('Home')),
                    DropdownMenuItem(value: 'WORK', child: Text('Work')),
                    DropdownMenuItem(value: 'CUSTOM', child: Text('Custom')),
                  ],
                  onChanged: (value) {
                    if (value != null) setState(() => _kind = value);
                  },
                ),
                TextFormField(
                    controller: _label,
                    maxLength: 80,
                    decoration: const InputDecoration(labelText: 'Name'),
                    validator: (text) => (text ?? '').trim().isEmpty
                        ? 'Enter a location name.'
                        : null),
                TextFormField(
                    controller: _address,
                    maxLength: 350,
                    decoration: const InputDecoration(
                        labelText: 'Address',
                        hintText: 'Street, locality or PIN code'),
                    validator: (text) => (text ?? '').trim().isEmpty
                        ? 'Enter the readable address.'
                        : null),
                Wrap(spacing: 8, children: [
                  OutlinedButton(
                      onPressed: _working ? null : _findAddress,
                      child: Text(_geocoding.isConfigured
                          ? 'Search address'
                          : 'Search shop addresses')),
                  OutlinedButton.icon(
                      onPressed: _working ? null : _useLocation,
                      icon: const Icon(Icons.my_location),
                      label: const Text('Use current location')),
                ]),
                const SizedBox(height: 12),
                const Text('Tap the map to place or move your pin.'),
                const SizedBox(height: 8),
                SizedBox(
                  height: 300,
                  child: FlutterMap(
                    mapController: _map,
                    options: MapOptions(
                      initialCenter: _pin ?? const LatLng(20.59, 78.96),
                      initialZoom: _pin == null ? 5 : 15,
                      onTap: (_, point) => setState(() => _pin = point),
                    ),
                    children: [
                      TileLayer(
                          urlTemplate:
                              'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                          userAgentPackageName: 'com.shopgenie.customer'),
                      if (_pin != null)
                        MarkerLayer(markers: [
                          Marker(
                              point: _pin!,
                              child: Icon(Icons.location_pin,
                                  color: Theme.of(context).colorScheme.primary,
                                  size: 34)),
                        ]),
                      const Align(
                          alignment: Alignment.bottomLeft,
                          child: ColoredBox(
                              color: Colors.white,
                              child: Text(' © OpenStreetMap contributors '))),
                    ],
                  ),
                ),
                if (_geocoding.isConfigured)
                  const Text('Address data by Geoapify',
                      textAlign: TextAlign.end),
                if (_working) const LinearProgressIndicator(),
                if (_message != null)
                  Padding(
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      child: Text(_message!)),
                const SizedBox(height: 12),
                FilledButton(
                    onPressed: _working ? null : _save,
                    child: const Text('Save location')),
              ]),
            ),
          ),
        ),
      );
}
