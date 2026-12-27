import 'product.dart';
import 'store_item.dart';

// ---------------------------------------------------------------------------
// ScanShop
// ---------------------------------------------------------------------------
// Represents one nearby shop returned by POST /api/products/scan/.
// All fields use safe parsing: values may arrive as num, String, or null.
class ScanShop {
  final int shopId;
  final String name;
  final String address;
  final String phone;
  final double price;
  final double stockQuantity;
  final double? distanceKm;
  final double? lat;
  final double? lng;

  const ScanShop({
    required this.shopId,
    required this.name,
    required this.address,
    required this.phone,
    required this.price,
    required this.stockQuantity,
    this.distanceKm,
    this.lat,
    this.lng,
  });

  factory ScanShop.fromJson(Map<String, dynamic> json) {
    return ScanShop(
      shopId: _parseInt(json['shop_id'] ?? json['shopId']) ?? 0,
      name: json['shop_name']?.toString() ??
          json['name']?.toString() ??
          '',
      address: json['address']?.toString() ?? '',
      phone: json['phone']?.toString() ?? '',
      price: _parseDouble(json['price'] ?? json['selling_price']) ?? 0.0,
      stockQuantity:
          _parseDouble(json['stock_quantity'] ?? json['stockQuantity']) ?? 0.0,
      distanceKm: _parseDouble(json['distance_km'] ?? json['distanceKm']),
      lat: _parseDouble(json['lat'] ?? json['latitude']),
      lng: _parseDouble(json['lng'] ?? json['longitude']),
    );
  }

  /// Builds a [StoreItem] from this scan shop so it can be passed to
  /// [onOpenShop] callbacks that expect a [StoreItem].
  StoreItem toStoreItem() {
    final distanceStr = distanceKm == null
        ? ''
        : '${distanceKm!.toStringAsFixed(1)} km';
    return StoreItem.fromJson({
      'id': shopId,
      'name': name,
      'address': address,
      'phone': phone,
      'lat': lat,
      'lng': lng,
      'distance': distanceStr,
    });
  }

  // ---- helpers ----

  static int? _parseInt(dynamic value) {
    if (value == null) return null;
    if (value is int) return value;
    if (value is num) return value.toInt();
    if (value is String) return int.tryParse(value.trim());
    return null;
  }

  static double? _parseDouble(dynamic value) {
    if (value == null) return null;
    if (value is double) return value;
    if (value is num) return value.toDouble();
    if (value is String) return double.tryParse(value.trim());
    return null;
  }
}

// ---------------------------------------------------------------------------
// ScanSuggestion
// ---------------------------------------------------------------------------
// A lower-confidence candidate returned when the scan is uncertain.
class ScanSuggestion {
  final String id;
  final String name;
  final String brand;
  final String size;
  final double price;
  final double confidence;

  const ScanSuggestion({
    required this.id,
    required this.name,
    required this.brand,
    required this.size,
    required this.price,
    required this.confidence,
  });

  factory ScanSuggestion.fromJson(Map<String, dynamic> json) {
    return ScanSuggestion(
      id: json['id']?.toString() ?? '',
      name: json['name']?.toString() ?? '',
      brand: json['brand']?.toString() ?? '',
      size: json['size']?.toString() ?? '',
      price: _parseDouble(json['price'] ?? json['selling_price']) ?? 0.0,
      confidence: _parseDouble(json['confidence']) ?? 0.0,
    );
  }

  static double? _parseDouble(dynamic value) {
    if (value == null) return null;
    if (value is double) return value;
    if (value is num) return value.toDouble();
    if (value is String) return double.tryParse(value.trim());
    return null;
  }
}

// ---------------------------------------------------------------------------
// ScanResponse
// ---------------------------------------------------------------------------
// Top-level result from POST /api/products/scan/.
// Never throws on missing keys; uses safe defaults throughout.
class ScanResponse {
  final bool found;
  final bool hasStockNearby;
  final double confidence;
  final String message;
  final Product? product;
  final List<ScanShop> shops;
  final List<ScanSuggestion> suggestions;

  const ScanResponse({
    required this.found,
    required this.hasStockNearby,
    required this.confidence,
    required this.message,
    this.product,
    required this.shops,
    required this.suggestions,
  });

  factory ScanResponse.fromJson(Map<String, dynamic> json) {
    // Parse product safely: Product.fromJson never throws.
    Product? parsedProduct;
    final rawProduct = json['product'];
    if (rawProduct is Map<String, dynamic>) {
      try {
        parsedProduct = Product.fromJson(rawProduct);
        // Treat an empty id as "no product".
        if (parsedProduct.id.isEmpty) parsedProduct = null;
      } catch (_) {
        parsedProduct = null;
      }
    }

    // Parse shops list.
    final List<ScanShop> parsedShops = [];
    final rawShops = json['shops'] ?? json['nearby_shops'];
    if (rawShops is List) {
      for (final item in rawShops) {
        if (item is Map<String, dynamic>) {
          try {
            parsedShops.add(ScanShop.fromJson(item));
          } catch (_) {
            // skip malformed entries
          }
        }
      }
    }

    // Parse suggestions list.
    final List<ScanSuggestion> parsedSuggestions = [];
    final rawSuggestions = json['suggestions'];
    if (rawSuggestions is List) {
      for (final item in rawSuggestions) {
        if (item is Map<String, dynamic>) {
          try {
            parsedSuggestions.add(ScanSuggestion.fromJson(item));
          } catch (_) {
            // skip malformed entries
          }
        }
      }
    }

    final bool found = json['found'] == true ||
        (json['found'] is String &&
            (json['found'] as String).toLowerCase() == 'true');
    final bool hasStockNearby = json['has_stock_nearby'] == true ||
        (json['has_stock_nearby'] is String &&
            (json['has_stock_nearby'] as String).toLowerCase() == 'true');

    double confidence = 0.0;
    final rawConf = json['confidence'];
    if (rawConf is num) {
      confidence = rawConf.toDouble();
    } else if (rawConf is String) {
      confidence = double.tryParse(rawConf.trim()) ?? 0.0;
    }

    return ScanResponse(
      found: found,
      hasStockNearby: hasStockNearby,
      confidence: confidence,
      message: json['message']?.toString() ?? '',
      product: parsedProduct,
      shops: parsedShops,
      suggestions: parsedSuggestions,
    );
  }
}

