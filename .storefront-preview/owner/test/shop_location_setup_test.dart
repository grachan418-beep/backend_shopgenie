import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:latlong2/latlong.dart';
import 'package:shopgenie_flutter/screens/shop_location_setup_screen.dart';
import 'package:shopgenie_flutter/services/shop_geocoding.dart';

class _FixtureMap extends ShopGeocoding {
  _FixtureMap() : super(apiKey: '');

  @override
  bool get isConfigured => true;

  @override
  Future<List<ShopAddress>> search(String query) async => [
        const ShopAddress(LatLng(12.97, 77.59), 'Fixture shop address'),
      ];

  @override
  Future<ShopAddress?> reverse(LatLng point) async =>
      ShopAddress(point, 'Fixture pin address');
}

void main() {
  for (final width in [390.0, 1024.0]) {
    testWidgets('search and pin movement update the address at width $width',
        (tester) async {
      final map = _FixtureMap();
      addTearDown(map.close);
      tester.view.physicalSize = Size(width, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
          MaterialApp(home: ShopLocationSetupScreen(geocoding: map)));
      final search = find.widgetWithText(
          TextField, 'Search address, locality or PIN code');
      await tester.enterText(search, '560001');
      await tester.tap(find.byTooltip('Search'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Fixture shop address'));
      await tester.pumpAndSettle();
      expect(find.text('Fixture shop address'), findsOneWidget);
      final instructions =
          find.text('Move the map to put the pin on your shop entrance.');
      await tester
          .tapAt(tester.getTopLeft(instructions) + const Offset(90, -100));
      await tester.pump(const Duration(seconds: 1));
      await tester.pumpAndSettle();
      expect(find.text('Fixture pin address'), findsOneWidget);
      final confirm =
          find.widgetWithText(FilledButton, 'Confirm shop location');
      expect(tester.widget<FilledButton>(confirm).onPressed, isNotNull);
    });
  }

  testWidgets('missing key has an explanation and cannot confirm a default pin',
      (tester) async {
    final geocoding = ShopGeocoding(apiKey: '');
    addTearDown(geocoding.close);
    await tester.pumpWidget(MaterialApp(
      home: ShopLocationSetupScreen(geocoding: geocoding),
    ));

    expect(find.textContaining('Geoapify key'), findsOneWidget);
    expect(find.text('Latitude'), findsNothing);
    expect(find.text('Longitude'), findsNothing);
    expect(find.text('Shop or building number'), findsOneWidget);
    expect(find.text('Nearby landmark (optional)'), findsOneWidget);
    final confirm = find.widgetWithText(FilledButton, 'Confirm shop location');
    expect(tester.widget<FilledButton>(confirm).onPressed, isNull);
  });

  test('address search and settled pin lookups cache results', () async {
    final requests = <Uri>[];
    final geocoding = ShopGeocoding(
      apiKey: 'fixture',
      client: MockClient((request) async {
        requests.add(request.url);
        return http.Response(
          '{"results":[{"lat":12.97,"lon":77.59,"formatted":"Fixture address","postcode":"560001"}]}',
          200,
        );
      }),
    );
    addTearDown(geocoding.close);

    expect((await geocoding.search('560001')).single.pincode, '560001');
    await geocoding.search(' 560001 ');
    expect((await geocoding.reverse(const LatLng(12.97, 77.59)))?.label,
        'Fixture address');
    await geocoding.reverse(const LatLng(12.970001, 77.590001));
    expect(requests.map((uri) => uri.path),
        ['/v1/geocode/search', '/v1/geocode/reverse']);
    expect(requests.first.queryParameters['text'], '560001');
    expect(requests.last.queryParameters['lat'], '12.97000');
  });

  test('quota failures are distinct and can be retried', () async {
    var calls = 0;
    final geocoding = ShopGeocoding(
      apiKey: 'fixture',
      client: MockClient((_) async => ++calls == 1
          ? http.Response('', 429)
          : http.Response('{"results":[]}', 200)),
    );
    addTearDown(geocoding.close);
    await expectLater(
        geocoding.search('Park'),
        throwsA(isA<ShopGeocodingUnavailable>()
            .having((error) => error.quotaReached, 'quota reached', isTrue)));
    expect(await geocoding.search('Park'), isEmpty);
  });
}
