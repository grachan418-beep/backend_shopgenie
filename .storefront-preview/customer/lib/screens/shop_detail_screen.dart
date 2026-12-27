import '../services/customer_api.dart';
import '../features/nearby_shops/services/shop_routing.dart';
import 'package:latlong2/latlong.dart';
import 'package:url_launcher/url_launcher.dart';
import 'storefront_feedback.dart';
import 'package:flutter/material.dart';
import '../widgets/customer_action.dart';
import 'package:flutter/services.dart';
import '../models/cart_item.dart';
import '../models/product_item.dart';
import '../models/store_item.dart';
import '../services/shop_api_service.dart';
import '../services/shop_service.dart';
import '../theme/app_colors.dart';

enum _ProductSort {
  priceAscending('Price: Low to High'),
  priceDescending('Price: High to Low'),
  name('Name: A to Z');

  const _ProductSort(this.label);
  final String label;
}

class ShopDetailScreen extends StatefulWidget {
  final StoreItem store;
  final VoidCallback onBack;
  final VoidCallback onStartScan;
  final Function(CartItem) onAddToCart;

  const ShopDetailScreen({
    super.key,
    required this.store,
    required this.onBack,
    required this.onStartScan,
    required this.onAddToCart,
  });

  @override
  State<ShopDetailScreen> createState() => _ShopDetailScreenState();
}

class _ShopDetailScreenState extends State<ShopDetailScreen> {
  Future<List<ProductItem>>? _productsFuture;

  final _api = CustomerApi();
  late Future<dynamic> _front;
  int _section = 0;
  final _search = TextEditingController();
  String _query = '';
  String? _category;
  bool _inStockOnly = false;
  _ProductSort? _sort;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  void _clearFilters() {
    setState(() {
      _search.clear();
      _query = '';
      _category = null;
      _inStockOnly = false;
      _sort = null;
    });
  }

  List<ProductItem> _visibleProducts(List<ProductItem> catalog) {
    final products = catalog.where((product) {
      final searchable = [
        product.name,
        product.brand,
        product.size,
        product.category
      ].join(' ').toLowerCase();
      return searchable.contains(_query) &&
          (_category == null || product.category.trim() == _category) &&
          (!_inStockOnly || product.inStock);
    }).toList();
    final compare = switch (_sort) {
      _ProductSort.priceAscending => (ProductItem a, ProductItem b) =>
          a.price.compareTo(b.price),
      _ProductSort.priceDescending => (ProductItem a, ProductItem b) =>
          b.price.compareTo(a.price),
      _ProductSort.name => (ProductItem a, ProductItem b) =>
          a.name.toLowerCase().compareTo(b.name.toLowerCase()),
      null => null,
    };
    if (compare != null) {
      products.sort((a, b) {
        final result = compare(a, b);
        return result == 0 ? a.id.compareTo(b.id) : result;
      });
    }
    return products;
  }

  Widget _productFilters(List<ProductItem> catalog) {
    final categories = catalog
        .map((p) => p.category.trim())
        .where((category) => category.isNotEmpty)
        .toSet()
        .toList()
      ..sort();
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(children: [
          ChoiceChip(
              label: const Text('All products'),
              selected: _category == null,
              onSelected: (_) => setState(() => _category = null)),
          for (final category in categories)
            Padding(
                padding: const EdgeInsets.only(left: 8),
                child: ChoiceChip(
                  label: Text(category),
                  selected: _category == category,
                  onSelected: (selected) =>
                      setState(() => _category = selected ? category : null),
                )),
        ]),
      ),
      Wrap(
          spacing: 12,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            FilterChip(
                label: const Text('In stock'),
                selected: _inStockOnly,
                onSelected: (selected) =>
                    setState(() => _inStockOnly = selected)),
            DropdownButton<_ProductSort>(
              value: _sort,
              hint: const Text('Sort products'),
              items: [
                for (final sort in _ProductSort.values)
                  DropdownMenuItem(value: sort, child: Text(sort.label))
              ],
              onChanged: (sort) => setState(() => _sort = sort),
            ),
            if (_category != null ||
                _inStockOnly ||
                _sort != null ||
                _query.isNotEmpty)
              TextButton(
                  onPressed: _clearFilters, child: const Text('Clear filters')),
          ]),
    ]);
  }

  @override
  void initState() {
    super.initState();
    _loadProducts();
  }

  void _loadProducts() {
    setState(() {
      _front = _api.shopRequest('${widget.store.id}/storefront/');
      _productsFuture = ShopService.fetchProductsForShop(widget.store.id);
    });
  }

  void _retryProducts() {
    setState(() {
      _productsFuture = ShopService.fetchProductsForShop(widget.store.id);
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          icon: const Icon(Icons.arrow_back_rounded),
          onPressed: widget.onBack,
        ),
        title: Text(widget.store.name),
        actions: [
          IconButton(
            tooltip: 'Follow shop',
            icon: const Icon(Icons.favorite_border),
            onPressed: () => performCustomerAction(context,
                resource: 'followed-shops',
                id: widget.store.id,
                shopId: widget.store.id,
                tab: 1),
          ),
          IconButton(
            tooltip: 'Share shop',
            icon: const Icon(Icons.share_outlined),
            onPressed: () async {
              final address = widget.store.address.trim();
              if (address.isEmpty) {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(
                      content: Text('No shop address is available.')),
                );
                return;
              }
              await Clipboard.setData(
                ClipboardData(text: '${widget.store.name}\n$address'),
              );
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text('Shop address copied.')),
              );
            },
          ),
        ],
      ),
      body: Center(
          child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 920),
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 90),
          children: [
            FutureBuilder<dynamic>(
                future: _front,
                builder: (context, snapshot) {
                  if (snapshot.hasError)
                    return ListTile(
                        title: const Text('Could not load storefront'),
                        trailing: TextButton(
                            onPressed: _loadProducts,
                            child: const Text('Reload storefront')));
                  if (!snapshot.hasData) return const LinearProgressIndicator();
                  final shop = snapshot.data as Map;
                  final lat = double.tryParse('${shop['latitude']}');
                  final lng = double.tryParse('${shop['longitude']}');
                  return Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Card(
                          margin: const EdgeInsets.only(bottom: 12),
                          clipBehavior: Clip.antiAlias,
                          child: Column(
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              children: [
                                if (shop['cover_image'] is String)
                                  Image.network(shop['cover_image'],
                                      height: 144,
                                      fit: BoxFit.cover,
                                      errorBuilder: (_, __, ___) =>
                                          const SizedBox.shrink()),
                                Padding(
                                    padding: const EdgeInsets.all(16),
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Row(children: [
                                          ClipRRect(
                                              borderRadius:
                                                  BorderRadius.circular(14),
                                              child: SizedBox(
                                                width: 48,
                                                height: 48,
                                                child: shop['logo'] is String
                                                    ? Image.network(
                                                        shop['logo'],
                                                        fit: BoxFit.cover,
                                                        errorBuilder: (_, __,
                                                                ___) =>
                                                            const Icon(Icons
                                                                .storefront_outlined))
                                                    : const Icon(Icons
                                                        .storefront_outlined),
                                              )),
                                          const SizedBox(width: 12),
                                          Expanded(
                                              child: Column(
                                                  crossAxisAlignment:
                                                      CrossAxisAlignment.start,
                                                  children: [
                                                Text(shop['name'],
                                                    style: theme
                                                        .textTheme.titleMedium
                                                        ?.copyWith(
                                                            fontWeight:
                                                                FontWeight
                                                                    .w700)),
                                                Text(shop['category'],
                                                    style: theme
                                                        .textTheme.bodySmall),
                                              ])),
                                          if (shop['status'] == 'PUBLISHED')
                                            Tooltip(
                                                message: 'Approved shop',
                                                child: Icon(
                                                    Icons.verified_outlined,
                                                    color: theme
                                                        .colorScheme.primary)),
                                        ]),
                                        const SizedBox(height: 12),
                                        Wrap(
                                            spacing: 12,
                                            runSpacing: 6,
                                            children: [
                                              if (shop['opening_status']
                                                  is String)
                                                Text(shop['opening_status'],
                                                    style: theme
                                                        .textTheme.labelMedium
                                                        ?.copyWith(
                                                            color: theme
                                                                .colorScheme
                                                                .primary)),
                                              Text(
                                                  shop['review_count'] == 0
                                                      ? 'No reviews yet'
                                                      : '${shop['average_rating']} stars · ${shop['review_count']} ${shop['review_count'] == 1 ? 'review' : 'reviews'}',
                                                  style: theme
                                                      .textTheme.bodySmall),
                                              if (widget
                                                  .store.distance.isNotEmpty)
                                                Text(widget.store.distance,
                                                    style: theme
                                                        .textTheme.bodySmall),
                                              Text(
                                                  '${shop['available_count']} available of ${shop['product_count']} products',
                                                  style: theme
                                                      .textTheme.bodySmall),
                                            ]),
                                        if (shop['business_hours'] is String &&
                                            shop['business_hours']
                                                .toString()
                                                .isNotEmpty &&
                                            (shop['weekly_hours'] as Map)
                                                .isEmpty)
                                          Padding(
                                              padding:
                                                  const EdgeInsets.only(top: 8),
                                              child: Text(
                                                  shop['business_hours'],
                                                  style: theme
                                                      .textTheme.bodySmall)),
                                        if (shop['address'] != '')
                                          Padding(
                                              padding: const EdgeInsets.only(
                                                  top: 10),
                                              child: Row(children: [
                                                const Icon(Icons.place_outlined,
                                                    size: 18),
                                                const SizedBox(width: 8),
                                                Expanded(
                                                    child: Text(shop['address'],
                                                        style: theme.textTheme
                                                            .bodyMedium)),
                                              ])),
                                        if (lat != null && lng != null)
                                          TextButton.icon(
                                              onPressed: () => launchUrl(
                                                  shopNavigationUrl(
                                                      LatLng(lat, lng),
                                                      TravelMode.drive),
                                                  mode: LaunchMode
                                                      .externalApplication),
                                              icon: const Icon(
                                                  Icons.directions_outlined),
                                              label:
                                                  const Text('Get directions')),
                                      ],
                                    )),
                              ]),
                        ),
                        SingleChildScrollView(
                            scrollDirection: Axis.horizontal,
                            child: Row(children: [
                              for (final entry in [
                                'Products',
                                'Offers',
                                'Reviews',
                                'About shop'
                              ].asMap().entries)
                                Padding(
                                    padding: const EdgeInsets.only(right: 6),
                                    child: ChoiceChip(
                                        label: Text(entry.value),
                                        selected: _section == entry.key,
                                        onSelected: (_) => setState(
                                            () => _section = entry.key))),
                            ])),
                        if (_section == 0)
                          Padding(
                              padding: const EdgeInsets.symmetric(vertical: 12),
                              child: TextField(
                                  controller: _search,
                                  onChanged: (s) => setState(
                                      () => _query = s.trim().toLowerCase()),
                                  decoration: const InputDecoration(
                                      prefixIcon: Icon(Icons.search),
                                      labelText: 'Search this shop'))),
                        if (_section == 1)
                          StorefrontOffers(
                              shopId: widget.store.id,
                              products: _productsFuture),
                        if (_section == 2)
                          StorefrontFeedback(
                              shopId: widget.store.id,
                              onChanged: _loadProducts),
                        if (_section == 3)
                          Padding(
                              padding: const EdgeInsets.all(20),
                              child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    if (shop['description'] != '')
                                      Text(shop['description'],
                                          style: theme.textTheme.bodyLarge),
                                    if (shop['landmark'] != '')
                                      Text('Landmark: ${shop['landmark']}'),
                                    const SizedBox(height: 12),
                                    Text('Business hours',
                                        style: theme.textTheme.titleMedium),
                                    if ((shop['weekly_hours'] as Map).isEmpty)
                                      Text(shop['business_hours'] == ''
                                          ? 'Hours unavailable'
                                          : shop['business_hours']),
                                    for (final e
                                        in (shop['weekly_hours'] as Map)
                                            .entries)
                                      Text(
                                          '${e.key.toString().toUpperCase()}   ${(e.value as List).join(" - ")}'),
                                    if (shop['opening_status'] ==
                                            'Temporarily closed' &&
                                        shop['closure_message'] != '')
                                      Text(shop['closure_message']),
                                  ])),
                      ]);
                }),
            if (_section == 0)
              // Products Section
              FutureBuilder<List<ProductItem>>(
                future: _productsFuture,
                builder: (context, snapshot) {
                  if (snapshot.connectionState == ConnectionState.waiting) {
                    return const Padding(
                      padding: EdgeInsets.all(32.0),
                      child: Center(
                        child: CircularProgressIndicator(),
                      ),
                    );
                  }

                  if (snapshot.hasError) {
                    final error = snapshot.error.toString();
                    final isNetwork = snapshot.error != null &&
                        isNetworkFailure(snapshot.error!);
                    return Padding(
                      padding: const EdgeInsets.all(24.0),
                      child: _buildProductErrorOverlay(error, isNetwork),
                    );
                  }

                  final catalog = snapshot.data ?? const <ProductItem>[];
                  final products = _visibleProducts(catalog);
                  final filters = _productFilters(catalog);

                  if (products.isEmpty) {
                    return Column(children: [
                      if (catalog.isNotEmpty) filters,
                      Padding(
                        padding: const EdgeInsets.all(32),
                        child: Text(
                          catalog.isEmpty
                              ? 'This shop currently has no published products available.'
                              : 'No matching published products.',
                          textAlign: TextAlign.center,
                        ),
                      ),
                    ]);
                  }

                  return Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      filters,
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            const Text(
                              'Products from this shop',
                              style: TextStyle(
                                  fontSize: 16, fontWeight: FontWeight.bold),
                            ),
                            Text(
                              products.length == 1
                                  ? '1 product'
                                  : '${products.length} products',
                              style: const TextStyle(
                                  fontSize: 12, color: Colors.grey),
                            ),
                          ],
                        ),
                      ),
                      ...products.map((p) {
                        return Card(
                            margin: const EdgeInsets.only(bottom: 8),
                            shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(14)),
                            child: Padding(
                              padding: const EdgeInsets.all(12),
                              child: Row(
                                children: [
                                  Container(
                                    width: 48,
                                    height: 48,
                                    decoration: BoxDecoration(
                                      color: AppColors.genieTeal
                                          .withValues(alpha: 0.08),
                                      borderRadius: BorderRadius.circular(12),
                                    ),
                                    alignment: Alignment.center,
                                    child: p.imageUrl == null
                                        ? const Icon(
                                            Icons.inventory_2_outlined,
                                            color: AppColors.genieTeal,
                                          )
                                        : Image.network(
                                            p.imageUrl!,
                                            fit: BoxFit.cover,
                                            errorBuilder: (_, __, ___) =>
                                                const Icon(
                                              Icons.inventory_2_outlined,
                                              color: AppColors.genieTeal,
                                            ),
                                          ),
                                  ),
                                  const SizedBox(width: 12),
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Text(
                                          p.name,
                                          style: const TextStyle(
                                              fontWeight: FontWeight.bold,
                                              fontSize: 13),
                                        ),
                                        const SizedBox(height: 2),
                                        Text(
                                          [
                                            p.brand,
                                            p.category,
                                            p.size,
                                          ]
                                              .where(
                                                  (value) => value.isNotEmpty)
                                              .join(' · '),
                                          style: const TextStyle(
                                              fontSize: 11, color: Colors.grey),
                                        ),
                                        if (p.description.isNotEmpty) ...[
                                          const SizedBox(height: 4),
                                          Text(
                                            p.description,
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                            style: const TextStyle(
                                              fontSize: 11,
                                              color: Colors.grey,
                                            ),
                                          ),
                                        ],
                                        const SizedBox(height: 4),
                                        Text(
                                          p.inStock
                                              ? 'In stock: ${p.stock} ${p.unit.toLowerCase()}'
                                              : 'Out of stock',
                                          style: TextStyle(
                                            fontSize: 11,
                                            color: p.inStock
                                                ? AppColors.genieTeal
                                                : Colors.redAccent,
                                          ),
                                        ),
                                        const SizedBox(height: 4),
                                        Row(
                                          children: [
                                            Text(
                                              '₹${p.price.toStringAsFixed(2)}',
                                              style: const TextStyle(
                                                fontWeight: FontWeight.bold,
                                                fontSize: 13,
                                                color: AppColors.genieTeal,
                                              ),
                                            ),
                                          ],
                                        ),
                                      ],
                                    ),
                                  ),
                                  IconButton(
                                    tooltip: 'Save product',
                                    icon: const Icon(Icons.bookmark_border),
                                    onPressed: () => performCustomerAction(
                                        context,
                                        resource: 'saved-products',
                                        id: p.id,
                                        shopId: widget.store.id,
                                        tab: 1),
                                  ),
                                  ElevatedButton(
                                    onPressed: p.inStock
                                        ? () {
                                            widget.onAddToCart(
                                              CartItem(
                                                id: p.id,
                                                storeId: p.storeId,
                                                name: p.name,
                                                price: p.price,
                                                emoji: p.emoji,
                                              ),
                                            );
                                          }
                                        : null,
                                    style: ElevatedButton.styleFrom(
                                      backgroundColor: AppColors.genieTeal,
                                      foregroundColor: Colors.white,
                                      padding: const EdgeInsets.symmetric(
                                          horizontal: 12, vertical: 8),
                                      shape: RoundedRectangleBorder(
                                          borderRadius:
                                              BorderRadius.circular(12)),
                                    ),
                                    child: Text(
                                        p.inStock
                                            ? 'Add to Bag'
                                            : 'Out of stock',
                                        style: TextStyle(
                                            fontSize: 12,
                                            fontWeight: FontWeight.bold)),
                                  ),
                                ],
                              ),
                            ));
                      }),
                    ],
                  );
                },
              ),
          ],
        ),
      )),
      bottomSheet: widget.store.selfCheckout
          ? Container(
              color: theme.colorScheme.surface,
              padding: const EdgeInsets.all(16),
              child: SizedBox(
                width: double.infinity,
                height: 48,
                child: ElevatedButton.icon(
                  onPressed: widget.onStartScan,
                  icon: const Icon(Icons.auto_awesome),
                  label: const Text('Launch AI Product Scan',
                      style: TextStyle(fontWeight: FontWeight.bold)),
                  style: ElevatedButton.styleFrom(
                    backgroundColor: AppColors.genieTeal,
                    foregroundColor: Colors.white,
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(16)),
                  ),
                ),
              ),
            )
          : null,
    );
  }

  Widget _buildProductErrorOverlay(String error, bool isNetwork) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    return Center(
      child: Container(
        margin: const EdgeInsets.all(24),
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(
          color: theme.colorScheme.surface,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
            color: isDark ? AppColors.darkBorder : const Color(0xFFFCA5A5),
          ),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              isNetwork ? Icons.wifi_off_rounded : Icons.cloud_off_rounded,
              size: 40,
              color: const Color(0xFFDC2626),
            ),
            const SizedBox(height: 12),
            const Text(
              'Could not load products',
              style: TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.bold,
                color: Color(0xFF1E293B),
              ),
            ),
            const SizedBox(height: 4),
            Text(
              isNetwork
                  ? 'Check your connection and try again.'
                  : error.isNotEmpty
                      ? error
                      : 'An unexpected error occurred.',
              style: const TextStyle(
                fontSize: 12,
                color: Color(0xFF64748B),
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 16),
            ElevatedButton.icon(
              onPressed: _retryProducts,
              icon: const Icon(Icons.refresh_rounded, size: 16),
              label: const Text('Retry'),
              style: ElevatedButton.styleFrom(
                backgroundColor: AppColors.genieTeal,
                foregroundColor: Colors.white,
                padding:
                    const EdgeInsets.symmetric(horizontal: 20, vertical: 10),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
