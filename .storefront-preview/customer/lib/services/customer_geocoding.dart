import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:latlong2/latlong.dart';

class CustomerAddress {
  const CustomerAddress(this.point, this.label, {this.pincode});

  final LatLng point;
  final String label;
  final String? pincode;
}

class CustomerGeocoding {
  CustomerGeocoding({
    http.Client? client,
    String apiKey = const String.fromEnvironment('CUSTOMER_GEOAPIFY_API_KEY'),
  })  : _client = client ?? http.Client(),
        _key = apiKey.trim();

  final http.Client _client;
  final String _key;
  final _cache = <String, List<CustomerAddress>>{};

  bool get isConfigured => _key.isNotEmpty;

  Future<List<CustomerAddress>> search(String query) => _lookup(
        'search',
        'search:${query.trim().toLowerCase()}',
        {'text': query.trim(), 'filter': 'countrycode:in', 'limit': '5'},
      );

  Future<CustomerAddress?> reverse(LatLng point) async {
    final lat = point.latitude.toStringAsFixed(5);
    final lon = point.longitude.toStringAsFixed(5);
    final results = await _lookup('reverse', 'reverse:$lat,$lon', {
      'lat': lat,
      'lon': lon,
      'limit': '1',
    });
    return results.isEmpty ? null : results.first;
  }

  Future<List<CustomerAddress>> _lookup(
    String endpoint,
    String cacheKey,
    Map<String, String> parameters,
  ) async {
    final cached = _cache[cacheKey];
    if (cached != null) return cached;
    if (!isConfigured) throw const CustomerGeocodingUnavailable();
    final uri = Uri.https('api.geoapify.com', '/v1/geocode/$endpoint', {
      ...parameters,
      'format': 'json',
      'apiKey': _key,
    });
    try {
      final response =
          await _client.get(uri).timeout(const Duration(seconds: 8));
      if (response.statusCode == 429) {
        throw const CustomerGeocodingUnavailable(quotaReached: true);
      }
      if (response.statusCode != 200)
        throw const CustomerGeocodingUnavailable();
      final decoded = jsonDecode(response.body);
      final rows = decoded is Map ? decoded['results'] : null;
      if (rows is! List) throw const CustomerGeocodingUnavailable();
      final addresses = <CustomerAddress>[];
      for (final row in rows.whereType<Map>()) {
        final lat = row['lat'];
        final lon = row['lon'];
        final label = row['formatted'];
        if (lat is! num ||
            lon is! num ||
            label is! String ||
            label.trim().isEmpty ||
            !lat.isFinite ||
            !lon.isFinite ||
            lat.abs() > 90 ||
            lon.abs() > 180) {
          continue;
        }
        final postcode = row['postcode']?.toString();
        addresses.add(CustomerAddress(
          LatLng(lat.toDouble(), lon.toDouble()),
          label.trim(),
          pincode: postcode != null && RegExp(r'^\d{6}$').hasMatch(postcode)
              ? postcode
              : null,
        ));
      }
      if (_cache.length >= 64) _cache.remove(_cache.keys.first);
      return _cache[cacheKey] = addresses;
    } on CustomerGeocodingUnavailable {
      rethrow;
    } catch (_) {
      throw const CustomerGeocodingUnavailable();
    }
  }

  void close() => _client.close();
}

class CustomerGeocodingUnavailable implements Exception {
  const CustomerGeocodingUnavailable({this.quotaReached = false});

  final bool quotaReached;

  String get message => quotaReached
      ? 'Address lookup is busy. Try again later or enter the address for your pin.'
      : 'Address lookup is unavailable. Try again or enter the address for your pin.';
}
