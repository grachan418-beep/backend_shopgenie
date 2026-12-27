import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:shopgenie/features/nearby_shops/services/shop_routing.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shopgenie/features/nearby_shops/services/location_service.dart';
import 'package:shopgenie/models/store_item.dart';
import 'package:shopgenie/screens/map_screen.dart';
import 'package:shopgenie/theme/app_theme.dart';

class _FakeLocationService implements LocationService {
  int requests = 0;

  @override
  Future<LocationResult> getCurrentLocation() async {
    requests++;
    return const LocationResult(status: LocationAccessStatus.denied);
  }

  @override
  Future<bool> openAppSettings() async => true;
}

StoreItem _shop(String id, String name) => StoreItem(
      id: id,
      name: name,
      category: 'Grocery',
      distance: '',
      rating: 'N/A',
      address: 'Address for $name',
      emoji: '🛒',
      selfCheckout: false,
      lat: 12.97,
      lng: 77.59,
    );

Widget _buildMapScreen({
  required Future<List<StoreItem>> Function() loadShops,
  required _FakeLocationService locationService,
  required ValueChanged<StoreItem> onSelectShop,
}) {
  return MaterialApp(
    home: MapScreen(
      currentLocation: 'Unknown',
      onSelectStore: onSelectShop,
      onOpenScanner: () {},
      locationService: locationService,
      loadShops: loadShops,
    ),
  );
}

void main() {
  testWidgets('requests location only after the map button and consent',
      (tester) async {
    final locationService = _FakeLocationService();
    await tester.pumpWidget(
      _buildMapScreen(
        loadShops: () async => [],
        locationService: locationService,
        onSelectShop: (_) {},
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Find shops near you'), findsNothing);

    await tester.tap(find.byTooltip('Use my current location'));
    await tester.pumpAndSettle();
    expect(find.text('Find shops near you'), findsOneWidget);
    expect(locationService.requests, 0);
    await tester.tap(find.text('Not now'));
    await tester.pumpAndSettle();
    expect(locationService.requests, 0);

    await tester.tap(find.byTooltip('Use my current location'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();
    expect(locationService.requests, 1);
  });

  testWidgets('lists real shops and opens the selected shop', (tester) async {
    final locationService = _FakeLocationService();
    StoreItem? selectedShop;
    final shop = _shop('shop-42', 'Backend Grocery');

    await tester.pumpWidget(
      _buildMapScreen(
        loadShops: () async => [shop],
        locationService: locationService,
        onSelectShop: (selected) => selectedShop = selected,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Find shops near you'), findsNothing);
    expect(locationService.requests, 0);

    await tester.tap(find.byTooltip('Show list'));
    await tester.pumpAndSettle();
    expect(find.text('Backend Grocery'), findsOneWidget);

    await tester.tap(find.text('Backend Grocery'));
    expect(selectedShop, same(shop));
  });

  testWidgets('shows an explicit empty state for no registered shops',
      (tester) async {
    await tester.pumpWidget(
      _buildMapScreen(
        loadShops: () async => [],
        locationService: _FakeLocationService(),
        onSelectShop: (_) {},
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Show list'));
    await tester.pumpAndSettle();

    expect(find.text('There are no registered shops to show yet.'),
        findsOneWidget);
  });

  testWidgets('keeps the shop list usable after backend failure',
      (tester) async {
    await tester.pumpWidget(
      _buildMapScreen(
        loadShops: () async => throw Exception('Backend unavailable'),
        locationService: _FakeLocationService(),
        onSelectShop: (_) {},
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Show list'));
    await tester.pumpAndSettle();

    expect(
        find.text('Could not load shops. Check your connection and try again.'),
        findsOneWidget);
    expect(find.text('Nearby Shops'), findsOneWidget);
  });

  for (final width in [390.0, 1100.0]) {
    testWidgets('shows shop details and route controls at width $width',
        (tester) async {
      await tester.binding.setSurfaceSize(Size(width, 760));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final captureKey = GlobalKey();
      final captureFolder = Platform.environment['SHOPGENIE_MAP_SCREENSHOTS'];
      if (captureFolder != null && width == 390) {
        final sdk = Platform.environment['FLUTTER_ROOT'];
        if (sdk == null) throw StateError('Set FLUTTER_ROOT for screenshots.');
        await tester.runAsync(() async {
          final fonts = '$sdk/bin/cache/artifacts/material_fonts';
          final textFont = FontLoader('MapScreenshotRoboto')
            ..addFont(File('$fonts/roboto-regular.ttf')
                .readAsBytes()
                .then(ByteData.sublistView));
          final iconFont = FontLoader('MaterialIcons')
            ..addFont(File('$fonts/materialicons-regular.otf')
                .readAsBytes()
                .then(ByteData.sublistView));
          await Future.wait([textFont.load(), iconFont.load()]);
        });
      }
      final modes = <TravelMode>[];
      final shop = _shop('fixture', 'Fixture Grocery');
      StoreItem? selection;
      await tester.pumpWidget(RepaintBoundary(
        key: captureKey,
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: AppTheme.lightTheme.copyWith(
            textTheme: AppTheme.lightTheme.textTheme.apply(
              fontFamily: captureFolder == null || width != 390
                  ? null
                  : 'MapScreenshotRoboto',
            ),
          ),
          home: MapScreen(
            currentLocation: 'Fixture starting point',
            preferredLocation: const DeviceLocation(
                latitude: 12.972, longitude: 77.588, accuracyMetres: 15),
            onSelectStore: (value) => selection = value,
            onOpenScanner: () {},
            loadShops: () async => [shop],
            loadProducts: (_) async => [],
            loadRoute: (origin, destination, mode) async {
              modes.add(mode);
              return ShopRoute([
                [origin, const LatLng(12.971, 77.588), destination]
              ], 680, 420);
            },
          ),
        ),
      ));
      await tester.pumpAndSettle();

      Future<void> capture(String name) async {
        if (captureFolder == null || width != 390) return;
        await tester.runAsync(() async {
          final boundary = captureKey.currentContext!.findRenderObject()
              as RenderRepaintBoundary;
          final image = await boundary.toImage(pixelRatio: 2);
          try {
            final bytes =
                (await image.toByteData(format: ui.ImageByteFormat.png))!;
            await File('$captureFolder/$name.png')
                .writeAsBytes(bytes.buffer.asUint8List());
          } finally {
            image.dispose();
          }
        });
      }

      expect(find.textContaining('Device accuracy'), findsOneWidget);
      expect(find.byType(CircleLayer), findsOneWidget);
      await capture('shopgenie-map');
      await tester.tap(find.byKey(const ValueKey('shop-marker-fixture')));
      await tester.pumpAndSettle();
      expect(find.textContaining('straight-line'), findsOneWidget);
      await tester.tap(find.text('Shop details'));
      await tester.pumpAndSettle();
      expect(find.text('0 listed products in stock'), findsOneWidget);
      expect(find.text('Save Shop'), findsOneWidget);
      await capture('shopgenie-shop-details');
      await tester.tap(find.text('View Products'));
      await tester.pumpAndSettle();
      expect(selection, same(shop));

      await tester.tap(find.text('Directions'));
      await tester.pumpAndSettle();
      expect(find.byType(PolylineLayer), findsOneWidget);
      expect(find.textContaining('680 m by road'), findsOneWidget);
      await capture('shopgenie-route');
      await tester.tap(find.text('Driving'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Walking').last);
      await tester.pumpAndSettle();
      expect(modes, [TravelMode.drive, TravelMode.walk]);
      await tester.tap(find.byTooltip('Close route'));
      await tester.pumpAndSettle();
      expect(find.byType(PolylineLayer), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }
}
