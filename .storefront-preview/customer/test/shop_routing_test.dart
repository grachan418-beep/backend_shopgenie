import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:latlong2/latlong.dart';
import 'package:shopgenie/features/nearby_shops/services/shop_routing.dart';

void main() {
  const origin = LatLng(12.97, 77.59);
  const destination = LatLng(12.98, 77.60);

  test('uses provider road geometry, totals, and caches a route', () async {
    var requests = 0;
    final routing = ShopRouting(
      apiKey: 'fixture',
      client: MockClient((request) async {
        requests++;
        expect(request.url.path, '/v1/routing');
        expect(request.url.queryParameters['mode'], 'motorcycle');
        expect(
            request.url.queryParameters['waypoints'], '12.97,77.59|12.98,77.6');
        return http.Response(
            jsonEncode({
              'features': [
                {
                  'properties': {'distance': 2000, 'time': 240},
                  'geometry': {
                    'type': 'MultiLineString',
                    'coordinates': [
                      [
                        [77.59, 12.97],
                        [77.60, 12.97],
                        [77.60, 12.98]
                      ]
                    ],
                  },
                }
              ],
            }),
            200);
      }),
    );
    addTearDown(routing.close);
    final route =
        await routing.directions(origin, destination, TravelMode.motorcycle);
    expect(
        route.lines.single, [origin, const LatLng(12.97, 77.60), destination]);
    expect(route.metres, 2000);
    expect(route.seconds, 240);
    expect(await routing.directions(origin, destination, TravelMode.motorcycle),
        same(route));
    expect(requests, 1);
  });

  test('quota failures produce a friendly error', () async {
    final routing = ShopRouting(
        apiKey: 'fixture',
        client: MockClient((_) async => http.Response('', 429)));
    addTearDown(routing.close);
    await expectLater(
        routing.directions(origin, destination, TravelMode.walk),
        throwsA(isA<RoutingException>()
            .having((e) => e.message, 'message', contains('limit'))));
  });

  test(
      'missing configuration and missing geometry never create a substitute route',
      () async {
    final unconfigured = ShopRouting(
        apiKey: '',
        client:
            MockClient((_) async => throw StateError('Unexpected request')));
    final empty = ShopRouting(
        apiKey: 'fixture',
        client: MockClient((_) async => http.Response('{"features":[]}', 200)));
    addTearDown(unconfigured.close);
    addTearDown(empty.close);
    for (final routing in [unconfigured, empty]) {
      await expectLater(
          routing.directions(origin, destination, TravelMode.drive),
          throwsA(isA<RoutingException>()));
    }
  });

  test('Google Maps handoff includes destination and selected mode', () {
    final url = shopNavigationUrl(destination, TravelMode.walk, origin: origin);
    expect(url.host, 'www.google.com');
    expect(url.queryParameters, containsPair('destination', '12.98,77.6'));
    expect(url.queryParameters, containsPair('origin', '12.97,77.59'));
    expect(url.queryParameters, containsPair('travelmode', 'walking'));
  });
}
