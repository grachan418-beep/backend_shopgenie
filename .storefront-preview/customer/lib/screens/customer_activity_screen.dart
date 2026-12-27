import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../models/product_item.dart';
import '../models/store_item.dart';
import '../providers/auth_provider.dart';
import '../services/customer_api.dart';
import 'customer_locations_screen.dart';

enum ActivitySection { products, shops, locations, preferences }

class CustomerActivityScreen extends StatefulWidget {
  const CustomerActivityScreen(
      {super.key, required this.section, this.onPreferredLocation});
  final ActivitySection section;
  final ValueChanged<Map<String, dynamic>?>? onPreferredLocation;

  @override
  State<CustomerActivityScreen> createState() => _CustomerActivityScreenState();
}

class _CustomerActivityScreenState extends State<CustomerActivityScreen> {
  final api = CustomerApi();
  Future<dynamic>? _data;
  String? _account;
  bool _working = false;

  String get _title => switch (widget.section) {
        ActivitySection.products => 'Saved Products',
        ActivitySection.shops => 'Followed Shops',
        ActivitySection.locations => 'Saved Locations',
        ActivitySection.preferences => 'Notification preferences',
      };
  String get _endpoint => switch (widget.section) {
        ActivitySection.products => '/saved-products/',
        ActivitySection.shops => '/followed-shops/',
        ActivitySection.locations => '/locations/',
        ActivitySection.preferences => '/notification-preferences/',
      };

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final auth = context.watch<AuthProvider>();
    final account = auth.isAuthenticated ? auth.user?.id : null;
    if (_account != account) {
      _account = account;
      _data = account == null ? null : api.request(_endpoint);
    }
  }

  Future<void> _change(Future<dynamic> Function() operation) async {
    setState(() => _working = true);
    try {
      await operation();
      if (!mounted) return;
      setState(() => _data = api.request(_endpoint));
    } catch (error) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text(error is CustomerApiException
              ? error.message
              : 'Could not update your account.'),
        ));
    } finally {
      if (mounted) setState(() => _working = false);
    }
  }

  Future<void> _signIn() async {
    try {
      await api.startGoogle();
    } catch (error) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
              content: Text(error is CustomerApiException
                  ? error.message
                  : 'Could not open Google sign-in.')),
        );
    }
  }

  Future<void> _editLocation([Map<String, dynamic>? row]) async {
    final result = await Navigator.push<Map<String, dynamic>>(
        context,
        MaterialPageRoute(
            builder: (_) => CustomerLocationEditor(location: row)));
    if (!mounted || result == null) return;
    await _change(() async {
      final saved = await api.request(
          row == null ? _endpoint : '$_endpoint${row['id']}/',
          method: row == null ? 'POST' : 'PATCH',
          body: result);
      if (saved is Map<String, dynamic> && saved['preferred'] == true) {
        widget.onPreferredLocation?.call(saved);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    return Scaffold(
      appBar: AppBar(
        title: Text(_title),
        actions: [
          if (_account != null)
            IconButton(
                tooltip: 'Refresh',
                onPressed: _working
                    ? null
                    : () => setState(() => _data = api.request(_endpoint)),
                icon: const Icon(Icons.refresh)),
        ],
      ),
      floatingActionButton:
          _account != null && widget.section == ActivitySection.locations
              ? FloatingActionButton.extended(
                  onPressed: _working ? null : () => _editLocation(),
                  icon: const Icon(Icons.add),
                  label: const Text('Add location'))
              : null,
      body: data == null
          ? Center(
              child: FilledButton(
                  onPressed: _signIn,
                  child: const Text('Continue with Google')))
          : FutureBuilder<dynamic>(
              future: data,
              builder: (context, snapshot) {
                if (snapshot.connectionState != ConnectionState.done)
                  return const Center(child: CircularProgressIndicator());
                if (snapshot.hasError) {
                  return Center(
                      child: TextButton(
                          onPressed: () =>
                              setState(() => _data = api.request(_endpoint)),
                          child:
                              const Text('Could not load this page. Retry')));
                }
                if (widget.section == ActivitySection.preferences) {
                  final prefs = snapshot.data as Map<String, dynamic>;
                  final choices = {
                    'price_changes': 'Saved product price changes',
                    'availability_updates': 'Saved product availability',
                    'followed_shop_updates': 'Updates from followed shops',
                    'platform_announcements': 'Important platform announcements',
                  };
                  return ListView(children: [
                    for (final item in choices.entries)
                      SwitchListTile(
                        title: Text(item.value),
                        value: prefs[item.key] == true,
                        onChanged: _working
                            ? null
                            : (value) => _change(
                                  () => api.request(_endpoint,
                                      method: 'PATCH', body: {item.key: value}),
                                ),
                      ),
                  ]);
                }
                final value = snapshot.data;
                final rows =
                    (value is List ? value : (value as Map)['results'] as List)
                        .cast<Map<String, dynamic>>();
                final more = value is Map && value['next'] != null;
                if (rows.isEmpty)
                  return Center(
                      child: Text(switch (widget.section) {
                    ActivitySection.products =>
                      'Save a product from search or a scan to find it here.',
                    ActivitySection.shops =>
                      'Follow a shop from its details page to find it here.',
                    _ => 'Add a location to use it for nearby shop discovery.',
                  }));
                return ListView(
                  padding: const EdgeInsets.fromLTRB(12, 12, 12, 96),
                  children: [
                    for (final row in rows) _row(row),
                    if (more)
                      TextButton(
                          onPressed:
                              _working ? null : () => _loadMore(value, rows),
                          child: const Text('Load more')),
                  ],
                );
              },
            ),
    );
  }

  Future<void> _loadMore(Map value, List<Map<String, dynamic>> current) async {
    final next = Uri.tryParse(value['next'].toString());
    final page = int.tryParse(next?.queryParameters['page'] ?? '');
    if (page == null || page < 2) return;
    final result =
        await api.request('$_endpoint?page=$page') as Map<String, dynamic>;
    if (!mounted) return;
    setState(() => _data = Future.value({
          ...result,
          'results': [...current, ...result['results'] as List]
        }));
  }

  Widget _row(Map<String, dynamic> row) {
    final id = row['id'];
    void remove() => _change(() async {
          await api.request('$_endpoint$id/', method: 'DELETE');
          if (widget.section == ActivitySection.locations &&
              row['preferred'] == true) {
            widget.onPreferredLocation?.call(null);
          }
        });
    if (widget.section == ActivitySection.locations) {
      return ListTile(
        title: Text(row['label'] as String),
        subtitle: Text(row['address'] as String),
        leading: Icon(row['preferred'] == true
            ? Icons.location_on
            : Icons.location_on_outlined),
        onTap: _working ? null : () => _editLocation(row),
        trailing: PopupMenuButton<String>(
          enabled: !_working,
          onSelected: (value) {
            if (value == 'remove') {
              remove();
            } else {
              _change(() async {
                final preferred =
                    await api.request('$_endpoint$id/prefer/', method: 'PUT');
                widget.onPreferredLocation
                    ?.call(preferred as Map<String, dynamic>);
              });
            }
          },
          itemBuilder: (_) => const [
            PopupMenuItem(value: 'prefer', child: Text('Use for Nearby Shops')),
            PopupMenuItem(value: 'remove', child: Text('Delete')),
          ],
        ),
      );
    }
    if (widget.section == ActivitySection.products) {
      final product = ProductItem.fromJson(row);
      return _productTile(product, remove: _working ? null : remove);
    }
    final shop = StoreItem.fromJson(row);
    final distance = row['distance_km'];
    return ListTile(
      leading: const Icon(Icons.storefront_outlined),
      title: Text(shop.name),
      subtitle: Text([shop.address, if (distance != null) '$distance km']
          .where((value) => value.isNotEmpty)
          .join(' · ')),
      onTap: () => Navigator.push(
          context,
          MaterialPageRoute<void>(
            builder: (_) => _FollowedShopDetails(shop: shop),
          )),
      trailing: IconButton(
          tooltip: 'Unfollow shop',
          onPressed: _working ? null : remove,
          icon: const Icon(Icons.remove_circle_outline)),
    );
  }
}

Widget _productTile(ProductItem product, {VoidCallback? remove}) => Builder(
      builder: (context) => ListTile(
        leading: _productImage(product),
        title: Text(product.name),
        subtitle: Text(
            '${product.storeName} · ₹${product.price.toStringAsFixed(2)} · ${product.inStock ? 'In stock' : 'Out of stock'}'),
        trailing: remove == null
            ? null
            : IconButton(
                tooltip: 'Remove saved product',
                onPressed: remove,
                icon: const Icon(Icons.bookmark_remove_outlined)),
        onTap: () => Navigator.push(
            context,
            MaterialPageRoute<void>(
              builder: (_) => Scaffold(
                appBar: AppBar(title: Text(product.name)),
                body: ListView(padding: const EdgeInsets.all(24), children: [
                  Center(child: _productImage(product, size: 156)),
                  const SizedBox(height: 16),
                  Text(product.storeName),
                  Text('₹${product.price.toStringAsFixed(2)}'),
                  Text(product.inStock ? 'In stock' : 'Out of stock'),
                  if (product.description.isNotEmpty) Text(product.description),
                ]),
              ),
            )),
      ),
    );

Widget _productImage(ProductItem product, {double size = 48}) {
  final url = product.imageUrl;
  return url == null
      ? const Icon(Icons.inventory_2_outlined)
      : Image.network(url,
          width: size,
          height: size,
          fit: BoxFit.contain,
          errorBuilder: (_, __, ___) => const Icon(Icons.inventory_2_outlined));
}

class _FollowedShopDetails extends StatefulWidget {
  const _FollowedShopDetails({required this.shop});
  final StoreItem shop;

  @override
  State<_FollowedShopDetails> createState() => _FollowedShopDetailsState();
}

class _FollowedShopDetailsState extends State<_FollowedShopDetails> {
  late final Future<dynamic> _products =
      CustomerApi().request('/followed-shops/${widget.shop.id}/products/');

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(widget.shop.name)),
        body: FutureBuilder<dynamic>(
          future: _products,
          builder: (context, snapshot) {
            if (snapshot.hasError)
              return const Center(
                  child: Text('Could not load this shop’s products.'));
            if (!snapshot.hasData)
              return const Center(child: CircularProgressIndicator());
            final rows = (snapshot.data as Map)['results'] as List;
            return ListView(children: [
              ListTile(
                  subtitle: Text(widget.shop.address),
                  title: Text(widget.shop.category)),
              if (rows.isEmpty)
                const ListTile(title: Text('No published products.')),
              for (final row in rows)
                _productTile(ProductItem.fromJson(row as Map<String, dynamic>)),
            ]);
          },
        ),
      );
}
