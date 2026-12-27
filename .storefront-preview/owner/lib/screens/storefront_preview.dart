import 'package:flutter/material.dart';

import '../services/api_service.dart';

class StorefrontPreview extends StatefulWidget {
  const StorefrontPreview({super.key});

  @override
  State<StorefrontPreview> createState() => _StorefrontPreviewState();
}

class _StorefrontPreviewState extends State<StorefrontPreview> {
  final _api = ApiService();
  late Future<List<dynamic>> _preview = _load();

  Future<List<dynamic>> _load() async {
    final owner = await _api.get('/api/shops/my_shop/', forceRefresh: true);
    final id = (owner as Map)['id'];
    return Future.wait([
      _api.get('/api/shops/$id/storefront/',
          requiresAuth: false, forceRefresh: true),
      _page('/api/products/', id),
      _page('/api/offers/', id),
      _api.get('/api/shops/$id/reviews/',
          requiresAuth: false, forceRefresh: true),
    ]);
  }

  Future<List<dynamic>> _page(String path, Object id) async {
    final rows = <dynamic>[];
    for (var page = 1;; page++) {
      final result = await _api.get(path,
          requiresAuth: false,
          forceRefresh: true,
          queryParams: {'shop': id, 'page': page});
      if (result is List) return result;
      rows.addAll((result as Map)['results'] as List);
      if (result['next'] == null) return rows;
    }
  }

  Widget _image(Object? url, double height) {
    if (url is! String || url.isEmpty) return const SizedBox.shrink();
    return Image.network(url,
        height: height,
        fit: BoxFit.cover,
        errorBuilder: (_, __, ___) => const SizedBox.shrink());
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Preview My Shop')),
      body: FutureBuilder<List<dynamic>>(
        future: _preview,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return Center(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
              const Text('Could not load the published storefront.'),
              TextButton(
                  onPressed: () => setState(() {
                        _preview = _load();
                      }),
                  child: const Text('Retry')),
            ]));
          }
          if (!snapshot.hasData) {
            return const Center(child: CircularProgressIndicator());
          }
          final data = snapshot.data!;
          final shop = data[0] as Map;
          final products = data[1] as List;
          final offers = data[2] as List;
          final reviews = data[3] as List;
          return Center(
              child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 920),
            child: ListView(padding: const EdgeInsets.all(16), children: [
              Card(
                  clipBehavior: Clip.antiAlias,
                  child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        _image(shop['cover_image'], 144),
                        ListTile(
                            leading: _image(shop['logo'], 48),
                            title: Text(shop['name'].toString(),
                                style: theme.textTheme.titleMedium),
                            subtitle: Text([shop['category'], shop['address']]
                                .whereType<String>()
                                .where((s) => s.isNotEmpty)
                                .join(' · ')),
                            trailing: shop['status'] == 'PUBLISHED'
                                ? const Tooltip(
                                    message: 'Approved shop',
                                    child: Icon(Icons.verified_outlined))
                                : null),
                        for (final key in [
                          'description',
                          'opening_status',
                          'business_hours'
                        ])
                          if (shop[key] is String &&
                              (shop[key] as String).isNotEmpty)
                            Padding(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 16, vertical: 4),
                                child: Text(shop[key] as String)),
                        if (shop['weekly_hours'] is Map)
                          for (final entry
                              in (shop['weekly_hours'] as Map).entries)
                            Padding(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 16, vertical: 4),
                                child: Text(
                                    '${entry.key}: ${(entry.value as List).join(' – ')}')),
                        const SizedBox(height: 8),
                      ])),
              Text('Products', style: theme.textTheme.titleMedium),
              if (products.isEmpty)
                const ListTile(title: Text('No published products.')),
              for (final product in products)
                Card(
                    child: ListTile(
                        leading: _image(product['display_image_url'] ?? product['image_url'], 42),
                        title: Text(product['name'].toString()),
                        subtitle: Text('₹${product['selling_price']}'))),
              Text('Offers', style: theme.textTheme.titleMedium),
              if (offers.isEmpty)
                const ListTile(title: Text('No active offers.')),
              for (final offer in offers)
                Card(
                    child: ListTile(
                        title: Text(offer['title'].toString()),
                        subtitle: Text(offer['description'].toString()))),
              Text('Reviews', style: theme.textTheme.titleMedium),
              ListTile(
                  title: Text(shop['average_rating'] == null
                      ? 'No reviews yet'
                      : '${shop['average_rating']} stars · ${shop['review_count']} reviews')),
              for (final review in reviews)
                Card(
                    child: ListTile(
                        title: Text('${review['rating']} stars'),
                        subtitle: Text(review['comment'].toString()))),
            ]),
          ));
        },
      ),
    );
  }
}
