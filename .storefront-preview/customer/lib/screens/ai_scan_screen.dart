import 'package:flutter/material.dart';
import '../widgets/customer_action.dart';
import 'package:image_picker/image_picker.dart';

import '../features/nearby_shops/services/location_service.dart';
import '../models/scan_result.dart';
import '../models/smart_bag_item.dart';
import '../models/store_item.dart';
import '../services/scan_api_service.dart';
import '../theme/app_colors.dart';

// ---------------------------------------------------------------------------
// AiScanScreen
// ---------------------------------------------------------------------------
// Drop-in companion to ScanScreen that uses the real backend scan endpoint.
// Constructor is identical to ScanScreen except for the extra [onOpenShop].
class AiScanScreen extends StatefulWidget {
  /// Called when the user adds a recognized product to the Smart Bag.
  final Function(SmartBagItem) onProductScanned;

  /// Called (if provided) after [onProductScanned] to switch to the bag tab.
  final VoidCallback? onGoToBag;

  /// Called (if provided) when the user taps a nearby shop row.
  final void Function(StoreItem)? onOpenShop;

  const AiScanScreen({
    super.key,
    required this.onProductScanned,
    this.onGoToBag,
    this.onOpenShop,
  });

  @override
  State<AiScanScreen> createState() => _AiScanScreenState();
}

// ---------------------------------------------------------------------------
// Screen state
// ---------------------------------------------------------------------------

enum _ScreenState {
  idle, // initial "Scan product" prompt
  analyzing, // waiting for the API
  result, // showing ScanResponse
  error, // showing ScanApiException
}

class _AiScanScreenState extends State<AiScanScreen> {
  final _picker = ImagePicker();
  final _locationService = const GeolocatorLocationService();

  _ScreenState _screenState = _ScreenState.idle;

  // Set when the location fetch came back denied / permanently denied / disabled.
  bool _locationUnavailable = false;
  bool _locationPermanentlyDenied = false;

  // Filled after a successful scan.
  ScanResponse? _response;

  // Filled on a failed scan.
  ScanApiException? _error;

  // ---- main scan flow ----

  Future<void> _startScan() async {
    // 1. Pick image from camera.
    final XFile? picked = await _picker.pickImage(
      source: ImageSource.camera,
      imageQuality: 85,
      maxWidth: 1600,
    );
    if (picked == null) return; // user cancelled — stay on idle

    // 2. Get location (non-blocking — a failure must not stop the scan).
    double? lat;
    double? lng;
    bool locationUnavailable = false;
    bool locationPermanentlyDenied = false;

    final locationResult = await _locationService.getCurrentLocation();
    if (locationResult.status == LocationAccessStatus.granted &&
        locationResult.location != null) {
      lat = locationResult.location!.latitude;
      lng = locationResult.location!.longitude;
    } else if (locationResult.status ==
        LocationAccessStatus.permanentlyDenied) {
      locationUnavailable = true;
      locationPermanentlyDenied = true;
    } else {
      locationUnavailable = true;
    }

    if (!mounted) return;
    setState(() {
      _screenState = _ScreenState.analyzing;
      _locationUnavailable = locationUnavailable;
      _locationPermanentlyDenied = locationPermanentlyDenied;
      _response = null;
      _error = null;
    });

    // 3. Call the API.
    try {
      final response = await ScanApiService.scan(
        imagePath: picked.path,
        image: picked,
        latitude: lat,
        longitude: lng,
      );
      if (!mounted) return;
      setState(() {
        _screenState = _ScreenState.result;
        _response = response;
      });
    } on ScanApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _screenState = _ScreenState.error;
        _error = e;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _screenState = _ScreenState.error;
        _error = ScanApiException(
          kind: ScanErrorKind.unavailable,
          message: 'An unexpected error occurred.',
        );
      });
    }
  }

  void _resetToIdle() {
    if (!mounted) return;
    setState(() {
      _screenState = _ScreenState.idle;
      _response = null;
      _error = null;
      _locationUnavailable = false;
      _locationPermanentlyDenied = false;
    });
  }

  // ---- build ----

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;

    return Scaffold(
      backgroundColor:
          isDark ? AppColors.darkBackground : const Color(0xFFF8FAFC),
      appBar: AppBar(
        backgroundColor: isDark ? AppColors.darkSurface : Colors.white,
        elevation: 0,
        title: const Text(
          'AI Product Scan',
          style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16),
        ),
        centerTitle: true,
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(20),
          child: _buildBody(isDark),
        ),
      ),
    );
  }

  Widget _buildBody(bool isDark) {
    switch (_screenState) {
      case _ScreenState.idle:
        return _buildIdleView(isDark);
      case _ScreenState.analyzing:
        return _buildAnalyzingView();
      case _ScreenState.result:
        return _buildResultView(isDark);
      case _ScreenState.error:
        return _buildErrorView(isDark);
    }
  }

  // ---- IDLE view ----

  Widget _buildIdleView(bool isDark) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        const SizedBox(height: 32),
        Container(
          width: 120,
          height: 120,
          decoration: BoxDecoration(
            color: AppColors.genieTeal.withValues(alpha: 0.1),
            shape: BoxShape.circle,
          ),
          child: const Icon(
            Icons.document_scanner_outlined,
            size: 56,
            color: AppColors.genieTeal,
          ),
        ),
        const SizedBox(height: 24),
        Text(
          'Scan a product',
          style: TextStyle(
            fontSize: 22,
            fontWeight: FontWeight.bold,
            color: isDark ? Colors.white : const Color(0xFF1E293B),
          ),
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 12),
        Text(
          'Place the product on a plain background, fill the frame, then tap the button below.',
          style: TextStyle(
            fontSize: 14,
            color: isDark ? Colors.white70 : Colors.grey[600],
            height: 1.5,
          ),
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 40),
        SizedBox(
          width: double.infinity,
          height: 52,
          child: ElevatedButton.icon(
            onPressed: _startScan,
            icon: const Icon(Icons.camera_alt_outlined),
            label: const Text(
              'Scan product',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
            ),
            style: ElevatedButton.styleFrom(
              backgroundColor: AppColors.genieTeal,
              foregroundColor: Colors.white,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(16),
              ),
            ),
          ),
        ),
      ],
    );
  }

  // ---- ANALYZING view ----

  Widget _buildAnalyzingView() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        const SizedBox(height: 60),
        const CircularProgressIndicator(color: AppColors.genieTeal),
        const SizedBox(height: 24),
        const Text(
          'Analyzing product…',
          style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
          textAlign: TextAlign.center,
        ),
        if (_locationUnavailable) ...[
          const SizedBox(height: 16),
          _locationNote(),
        ],
      ],
    );
  }

  // ---- RESULT view ----

  Widget _buildResultView(bool isDark) {
    final response = _response;
    if (response == null) return const SizedBox.shrink();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (_locationUnavailable) ...[
          _locationNote(),
          const SizedBox(height: 12),
        ],

        // --- found ---
        if (response.found && response.product != null) ...[
          _buildProductCard(response.product!, isDark),
          const SizedBox(height: 20),
          if (response.shops.isNotEmpty) ...[
            const Text(
              'Nearby shops',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            ...response.shops
                .map((shop) => _buildShopRow(shop, response.product!, isDark)),
            const SizedBox(height: 20),
            _addToBagButton(response.product!),
          ] else ...[
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: isDark ? AppColors.darkSurface : Colors.white,
                borderRadius: BorderRadius.circular(14),
                border: Border.all(
                  color:
                      isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0),
                ),
              ),
              child: const Text(
                'No shop near you has this in stock right now.',
                style: TextStyle(fontSize: 14, color: Colors.grey),
                textAlign: TextAlign.center,
              ),
            ),
            const SizedBox(height: 20),
            _addToBagButton(response.product!),
          ],
        ]

        // --- not found with suggestions ---
        else if (!response.found && response.suggestions.isNotEmpty) ...[
          _buildInfoBox(
            icon: Icons.help_outline_rounded,
            iconColor: AppColors.sparkAmber,
            title: 'Not sure. Did you mean:',
            isDark: isDark,
          ),
          const SizedBox(height: 12),
          ...response.suggestions.take(3).map(
                (s) => _buildSuggestionRow(s, isDark),
              ),
          const SizedBox(height: 20),
          _retakeButton(),
        ]

        // --- not found, no suggestions ---
        else ...[
          _buildInfoBox(
            icon: Icons.search_off_rounded,
            iconColor: Colors.redAccent,
            title: response.message.isNotEmpty
                ? response.message
                : 'Product not recognised.',
            isDark: isDark,
          ),
          const SizedBox(height: 20),
          _retakeButton(),
        ],

        const SizedBox(height: 12),
        _scanAgainButton(),
      ],
    );
  }

  // ---- ERROR view ----

  Widget _buildErrorView(bool isDark) {
    final error = _error;
    if (error == null) return const SizedBox.shrink();

    final IconData icon;
    final String title;
    final Color iconColor;
    bool showRetry = false;

    switch (error.kind) {
      case ScanErrorKind.unauthorized:
        icon = Icons.lock_outline_rounded;
        iconColor = Colors.redAccent;
        title = 'Your session expired. Please log in again.';
      case ScanErrorKind.invalidImage:
        icon = Icons.image_not_supported_outlined;
        iconColor = AppColors.sparkAmber;
        title = error.message;
      case ScanErrorKind.unavailable:
        icon = Icons.cloud_off_rounded;
        iconColor = Colors.grey;
        title = 'Scanning is temporarily unavailable. Try again later.';
      case ScanErrorKind.network:
        icon = Icons.wifi_off_rounded;
        iconColor = Colors.orangeAccent;
        title = 'Cannot reach the server. Check your connection.';
        showRetry = true;
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        const SizedBox(height: 20),
        _buildInfoBox(
          icon: icon,
          iconColor: iconColor,
          title: title,
          isDark: isDark,
        ),
        const SizedBox(height: 20),
        if (error.kind == ScanErrorKind.invalidImage ||
            error.kind == ScanErrorKind.unavailable && !showRetry)
          _retakeButton(),
        if (showRetry) ...[
          SizedBox(
            width: double.infinity,
            height: 48,
            child: ElevatedButton.icon(
              onPressed: _startScan,
              icon: const Icon(Icons.refresh_rounded),
              label: const Text(
                'Retry',
                style: TextStyle(fontWeight: FontWeight.bold),
              ),
              style: ElevatedButton.styleFrom(
                backgroundColor: AppColors.genieTeal,
                foregroundColor: Colors.white,
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14)),
              ),
            ),
          ),
        ],
        const SizedBox(height: 12),
        _scanAgainButton(),
      ],
    );
  }

  // ---- product card ----

  Widget _buildProductCard(dynamic product, bool isDark) {
    // product is models/product.dart :: Product
    final String name = product.name as String? ?? '';
    final String brand = product.brand as String? ?? '';
    final String size = product.size as String? ?? '';
    final double price = (product.price as num?)?.toDouble() ?? 0.0;
    final String? imageUrl = product.image as String?;
    final double confidence = (product.confidence as num?)?.toDouble() ?? 0.0;
    final int confPct = (confidence * 100).round();

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: isDark ? AppColors.darkSurface : Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: AppColors.aiViolet.withValues(alpha: 0.15),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(Icons.auto_awesome,
                        size: 12, color: AppColors.sparkAmber),
                    const SizedBox(width: 4),
                    Text(
                      'AI: $confPct% confident',
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.bold,
                        color: AppColors.aiVioletDark,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 72,
                height: 72,
                decoration: BoxDecoration(
                  color: AppColors.genieTeal.withValues(alpha: 0.08),
                  borderRadius: BorderRadius.circular(14),
                ),
                alignment: Alignment.center,
                child: imageUrl != null && imageUrl.isNotEmpty
                    ? ClipRRect(
                        borderRadius: BorderRadius.circular(14),
                        child: Image.network(
                          imageUrl,
                          width: 72,
                          height: 72,
                          fit: BoxFit.cover,
                          errorBuilder: (_, __, ___) => const Icon(
                            Icons.inventory_2_outlined,
                            color: AppColors.genieTeal,
                            size: 32,
                          ),
                        ),
                      )
                    : const Icon(
                        Icons.inventory_2_outlined,
                        color: AppColors.genieTeal,
                        size: 32,
                      ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      name,
                      style: const TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    if (brand.isNotEmpty) ...[
                      const SizedBox(height: 2),
                      Text(brand,
                          style: const TextStyle(
                              fontSize: 12, color: Colors.grey)),
                    ],
                    if (size.isNotEmpty) ...[
                      const SizedBox(height: 2),
                      Text('Size: $size',
                          style: const TextStyle(
                              fontSize: 11, color: Colors.grey)),
                    ],
                    const SizedBox(height: 6),
                    Text(
                      '₹${price.toStringAsFixed(2)}',
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.bold,
                        color: AppColors.genieTeal,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  // ---- shop row ----

  Widget _buildShopRow(ScanShop shop, dynamic product, bool isDark) {
    final double price = shop.price;
    final double stock = shop.stockQuantity;
    final String distance = shop.distanceKm != null
        ? '${shop.distanceKm!.toStringAsFixed(1)} km'
        : '';

    return GestureDetector(
      onTap: widget.onOpenShop != null
          ? () => widget.onOpenShop!(shop.toStoreItem())
          : null,
      child: Container(
        margin: const EdgeInsets.only(bottom: 10),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: isDark ? AppColors.darkSurface : Colors.white,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0),
          ),
        ),
        child: Row(
          children: [
            Container(
              width: 40,
              height: 40,
              decoration: BoxDecoration(
                color: AppColors.genieTeal.withValues(alpha: 0.1),
                shape: BoxShape.circle,
              ),
              child: const Icon(Icons.store_outlined,
                  color: AppColors.genieTeal, size: 20),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    shop.name,
                    style: const TextStyle(
                        fontSize: 13, fontWeight: FontWeight.bold),
                  ),
                  if (shop.address.isNotEmpty)
                    Text(
                      shop.address,
                      style: const TextStyle(fontSize: 11, color: Colors.grey),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  const SizedBox(height: 4),
                  Row(
                    children: [
                      Text(
                        '₹${price.toStringAsFixed(2)}',
                        style: const TextStyle(
                          fontSize: 13,
                          fontWeight: FontWeight.bold,
                          color: AppColors.genieTeal,
                        ),
                      ),
                      const SizedBox(width: 10),
                      Text(
                        'Stock: ${stock.toStringAsFixed(0)}',
                        style:
                            const TextStyle(fontSize: 11, color: Colors.grey),
                      ),
                      if (distance.isNotEmpty) ...[
                        const SizedBox(width: 10),
                        Text(
                          distance,
                          style:
                              const TextStyle(fontSize: 11, color: Colors.grey),
                        ),
                      ],
                    ],
                  ),
                ],
              ),
            ),
            if (widget.onOpenShop != null)
              const Icon(Icons.chevron_right, color: Colors.grey, size: 20),
          ],
        ),
      ),
    );
  }

  // ---- suggestion row ----

  Widget _buildSuggestionRow(ScanSuggestion s, bool isDark) {
    final int confPct = (s.confidence * 100).round();
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: BoxDecoration(
        color: isDark ? AppColors.darkSurface : Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0),
        ),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  s.name,
                  style: const TextStyle(
                      fontSize: 13, fontWeight: FontWeight.bold),
                ),
                if (s.brand.isNotEmpty || s.size.isNotEmpty)
                  Text(
                    [s.brand, s.size].where((v) => v.isNotEmpty).join(' · '),
                    style: const TextStyle(fontSize: 11, color: Colors.grey),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Text(
            '${s.price.toStringAsFixed(0)} · $confPct%',
            style: const TextStyle(fontSize: 11, color: Colors.grey),
          ),
        ],
      ),
    );
  }

  // ---- info box (generic status card) ----

  Widget _buildInfoBox({
    required IconData icon,
    required Color iconColor,
    required String title,
    required bool isDark,
  }) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: isDark ? AppColors.darkSurface : Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0),
        ),
      ),
      child: Column(
        children: [
          Icon(icon, size: 40, color: iconColor),
          const SizedBox(height: 10),
          Text(
            title,
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w500),
          ),
        ],
      ),
    );
  }

  // ---- location note ----

  Widget _locationNote() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: const [
            Icon(Icons.location_off_outlined,
                size: 14, color: Colors.orangeAccent),
            SizedBox(width: 6),
            Expanded(
              child: Text(
                'Location is off, distances are not available.',
                style: TextStyle(fontSize: 12, color: Colors.orangeAccent),
              ),
            ),
          ],
        ),
        if (_locationPermanentlyDenied)
          TextButton(
            onPressed: _locationService.openAppSettings,
            child: const Text(
              'Open app settings',
              style: TextStyle(fontSize: 12),
            ),
          ),
      ],
    );
  }

  // ---- action buttons ----

  Widget _addToBagButton(dynamic product) {
    return Column(children: [
      OutlinedButton.icon(
        icon: const Icon(Icons.bookmark_border),
        label: const Text('Save product'),
        onPressed: () => performCustomerAction(context,
            resource: 'saved-products', id: product.id as String, tab: 2),
      ),
      SizedBox(
        width: double.infinity,
        height: 48,
        child: ElevatedButton.icon(
          onPressed: () {
            // product is a Product from models/product.dart.
            // SmartBagItem.fromProduct(Product) is defined in smart_bag_item.dart.
            widget.onProductScanned(SmartBagItem.fromProduct(product));
          },
          icon: const Icon(Icons.shopping_bag_outlined),
          label: const Text(
            'Add to Smart Bag',
            style: TextStyle(fontWeight: FontWeight.bold),
          ),
          style: ElevatedButton.styleFrom(
            backgroundColor: AppColors.genieTeal,
            foregroundColor: Colors.white,
            shape:
                RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
          ),
        ),
      ),
    ]);
  }

  Widget _retakeButton() {
    return SizedBox(
      width: double.infinity,
      height: 48,
      child: OutlinedButton.icon(
        onPressed: _startScan,
        icon: const Icon(Icons.camera_alt_outlined),
        label: const Text(
          'Retake photo',
          style: TextStyle(fontWeight: FontWeight.bold),
        ),
        style: OutlinedButton.styleFrom(
          foregroundColor: AppColors.genieTeal,
          side: const BorderSide(color: AppColors.genieTeal),
          shape:
              RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        ),
      ),
    );
  }

  Widget _scanAgainButton() {
    return SizedBox(
      width: double.infinity,
      height: 48,
      child: TextButton.icon(
        onPressed: _resetToIdle,
        icon: const Icon(Icons.refresh_rounded, size: 18),
        label: const Text(
          'Scan again',
          style: TextStyle(fontWeight: FontWeight.bold),
        ),
        style: TextButton.styleFrom(
          foregroundColor: AppColors.genieTeal,
          shape:
              RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        ),
      ),
    );
  }
}
