import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:latlong2/latlong.dart';

enum TravelMode {
  walk('Walking', 'walking'),
  motorcycle('Two-wheeler', 'two-wheeler'),
  drive('Driving', 'driving');

  const TravelMode(this.label, this.googleMode);
  final String label;
  final String googleMode;
}

class ShopRoute {
  const ShopRoute(this.lines, this.metres, this.seconds);

  final List<List<LatLng>> lines;
  final double metres;
  final double seconds;
}

class RoutingException implements Exception {
  const RoutingException(this.message);
  final String message;
}

class ShopRouting {
  ShopRouting({
    http.Client? client,
    String apiKey = const String.fromEnvironment('CUSTOMER_GEOAPIFY_API_KEY'),
  })  : _client = client ?? http.Client(),
        _key = apiKey.trim();

  final http.Client _client;
  final String _key;
  final _cache = <Uri, (DateTime, ShopRoute)>{};
  DateTime? _lastRequest;

  void close() => _client.close();

  Future<ShopRoute> directions(
      LatLng origin, LatLng destination, TravelMode mode) async {
    if (_key.isEmpty) {
      throw const RoutingException(
          'Route previews are unavailable. You can still open Google Maps.');
    }
    final uri = Uri.https('api.geoapify.com', '/v1/routing', {
      'waypoints':
          '${origin.latitude},${origin.longitude}|${destination.latitude},${destination.longitude}',
      'mode': mode.name,
      'format': 'geojson',
      'units': 'metric',
      'apiKey': _key,
    });
    final now = DateTime.now();
    final cached = _cache[uri];
    if (cached != null &&
        now.difference(cached.$1) < const Duration(minutes: 5)) {
      return cached.$2;
    }
    if (_lastRequest case final last?
        when now.difference(last) < const Duration(seconds: 1)) {
      throw const RoutingException('Please wait a moment before trying again.');
    }
    _lastRequest = now;
    try {
      final response =
          await _client.get(uri).timeout(const Duration(seconds: 12));
      if (response.statusCode == 429) {
        throw const RoutingException(
            'The routing service has reached its limit. Try again later or open Google Maps.');
      }
      if (response.statusCode != 200) {
        throw const RoutingException(
            'The routing service could not provide a route. Try another travel mode or open Google Maps.');
      }
      final json = jsonDecode(response.body) as Map<String, dynamic>;
      final feature = (json['features'] as List).first as Map;
      final properties = feature['properties'] as Map;
      final geometry = feature['geometry'] as Map;
      final coordinates = geometry['coordinates'] as List;
      final segments = switch (geometry['type']) {
        'LineString' => [coordinates],
        'MultiLineString' => coordinates,
        _ => throw const FormatException(),
      };
      final lines = segments
          .map((segment) => (segment as List).map((point) {
                final pair = point as List;
                final lon = (pair[0] as num).toDouble();
                final lat = (pair[1] as num).toDouble();
                if (!lat.isFinite ||
                    !lon.isFinite ||
                    lat.abs() > 90 ||
                    lon.abs() > 180) {
                  throw const FormatException();
                }
                return LatLng(lat, lon);
              }).toList())
          .toList();
      final metres = (properties['distance'] as num).toDouble();
      final seconds = (properties['time'] as num).toDouble();
      if (lines.isEmpty ||
          lines.any((line) => line.length < 2) ||
          !metres.isFinite ||
          metres < 0 ||
          !seconds.isFinite ||
          seconds < 0) {
        throw const FormatException();
      }
      final route = ShopRoute(lines, metres, seconds);
      if (_cache.length >= 16) _cache.remove(_cache.keys.first);
      _cache[uri] = (now, route);
      return route;
    } on RoutingException {
      rethrow;
    } catch (_) {
      throw const RoutingException(
          'Could not load a route. Check your connection or open Google Maps.');
    }
  }
}

Uri shopNavigationUrl(LatLng destination, TravelMode mode, {LatLng? origin}) =>
    Uri.https('www.google.com', '/maps/dir/', {
      'api': '1',
      'destination': '${destination.latitude},${destination.longitude}',
      'travelmode': mode.googleMode,
      'dir_action': 'navigate',
      if (origin != null) 'origin': '${origin.latitude},${origin.longitude}',
    });
