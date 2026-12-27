import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../providers/auth_provider.dart';
import '../services/customer_api.dart';
import '../services/shop_api_service.dart';
import '../models/offer_item.dart';
import '../models/product_item.dart';

class StorefrontOffers extends StatefulWidget {
  const StorefrontOffers(
      {super.key, required this.shopId, required this.products});
  final Future<List<ProductItem>>? products;
  final String shopId;
  @override
  State<StorefrontOffers> createState() => _OffersState();
}

class _OffersState extends State<StorefrontOffers> {
  final api = ShopApiService();
  late Future<List<OfferItem>> offers = api.fetchOffers(shopId: widget.shopId);
  @override
  void dispose() {
    api.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<List<OfferItem>>(
      future: offers,
      builder: (context, s) {
        if (s.hasError)
          return TextButton(
              onPressed: () => setState(() {
                    offers = api.fetchOffers(shopId: widget.shopId);
                  }),
              child: const Text('Retry loading offers'));
        if (!s.hasData) return const LinearProgressIndicator();
        if (s.data!.isEmpty)
          return const Padding(
              padding: EdgeInsets.all(24), child: Text('No active offers.'));
        return Column(children: [
          const ListTile(
              title: Text('In-store promotions'),
              subtitle: Text(
                  'Confirm terms and availability at the shop. Listed product prices remain the same.')),
          for (final o in s.data!)
            Card(
                clipBehavior: Clip.antiAlias,
                margin: const EdgeInsets.only(bottom: 8),
                child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (o.banner != null)
                        Image.network(o.banner!,
                            height: 120,
                            fit: BoxFit.cover,
                            errorBuilder: (_, __, ___) =>
                                const SizedBox.shrink()),
                      ListTile(
                          title: Text(o.title),
                          subtitle: Text([o.description, o.terms, o.validTill]
                              .where((part) => part.isNotEmpty)
                              .join('\n'))),
                      if (o.productIds.isNotEmpty)
                        FutureBuilder<List<ProductItem>>(
                          future: widget.products,
                          builder: (context, snapshot) {
                            final names =
                                (snapshot.data ?? const <ProductItem>[])
                                    .where((product) =>
                                        o.productIds.contains(product.id))
                                    .map((product) => product.name)
                                    .join(', ');
                            return names.isEmpty
                                ? const SizedBox.shrink()
                                : Padding(
                                    padding: const EdgeInsets.fromLTRB(
                                        16, 0, 16, 12),
                                    child: Text('Applies to: $names',
                                        style: Theme.of(context)
                                            .textTheme
                                            .bodySmall),
                                  );
                          },
                        ),
                    ]))
        ]);
      });
}

class StorefrontFeedback extends StatefulWidget {
  const StorefrontFeedback(
      {super.key, required this.shopId, required this.onChanged});
  final String shopId;
  final VoidCallback onChanged;
  @override
  State<StorefrontFeedback> createState() => _FeedbackState();
}

class _FeedbackState extends State<StorefrontFeedback> {
  final api = CustomerApi();
  late Future<dynamic> reviews = api.shopRequest('${widget.shopId}/reviews/');
  void reload() {
    setState(() {
      reviews = api.shopRequest('${widget.shopId}/reviews/');
    });
    widget.onChanged();
  }

  void message(String s) {
    if (mounted)
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(s)));
  }

  Future<void> edit() async {
    try {
      if (!context.read<AuthProvider>().isAuthenticated) {
        await api.startGoogle();
        return;
      }
      final path = '${widget.shopId}/my-review/';
      final mine = await api.shopRequest(path, authenticated: true) as Map;
      if (!mounted) return;
      int stars = mine['rating'] ?? 0;
      String comment = mine['comment'] ?? '';
      final action = await showDialog<String>(
          context: context,
          builder: (ctx) => StatefulBuilder(
              builder: (ctx, update) => AlertDialog(
                      title: const Text('Your review'),
                      content: SingleChildScrollView(
                          child:
                              Column(mainAxisSize: MainAxisSize.min, children: [
                        Wrap(children: [
                          for (int n = 1; n <= 5; n++)
                            IconButton(
                                tooltip: '$n stars',
                                icon: Icon(n <= stars
                                    ? Icons.star
                                    : Icons.star_border),
                                onPressed: () => update(() => stars = n))
                        ]),
                        TextFormField(
                            initialValue: comment,
                            maxLines: 3,
                            maxLength: 1200,
                            onChanged: (v) => comment = v,
                            decoration: const InputDecoration(
                                labelText: 'Comment (optional)')),
                      ])),
                      actions: [
                        if (mine.isNotEmpty)
                          TextButton(
                              onPressed: () => Navigator.pop(ctx, 'DELETE'),
                              child: const Text('Delete review')),
                        TextButton(
                            onPressed: () => Navigator.pop(ctx),
                            child: const Text('Cancel')),
                        FilledButton(
                            onPressed: stars == 0
                                ? null
                                : () => Navigator.pop(ctx, 'PUT'),
                            child: const Text('Save review')),
                      ])));
      if (action == null) return;
      await api.shopRequest(path,
          authenticated: true,
          method: action,
          body: action == 'PUT' ? {'rating': stars, 'comment': comment} : null);
      if (mounted) reload();
    } catch (e) {
      message(e.toString());
    }
  }

  Future<void> report(String target, int id) async {
    try {
      if (!context.read<AuthProvider>().isAuthenticated) {
        await api.startGoogle();
        return;
      }
      String reason = '';
      final value = await showDialog<String>(
          context: context,
          builder: (ctx) => AlertDialog(
                  title: const Text('Report content'),
                  content: TextField(
                      maxLength: 500,
                      onChanged: (v) => reason = v,
                      decoration: const InputDecoration(labelText: 'Reason')),
                  actions: [
                    TextButton(
                        onPressed: () => Navigator.pop(ctx),
                        child: const Text('Cancel')),
                    FilledButton(
                        onPressed: () => Navigator.pop(ctx, reason.trim()),
                        child: const Text('Submit'))
                  ]));
      if (value == null || value.isEmpty) return;
      await api.shopRequest('feedback/$target/$id/report/',
          authenticated: true, method: 'POST', body: {'reason': value});
      message('Report submitted.');
    } catch (e) {
      message(e.toString());
    }
  }

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.all(16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        OutlinedButton.icon(
            onPressed: edit,
            icon: const Icon(Icons.rate_review_outlined),
            label: const Text('Your review')),
        FutureBuilder<dynamic>(
            future: reviews,
            builder: (context, s) {
              if (s.hasError)
                return TextButton(
                    onPressed: reload,
                    child: const Text('Retry loading reviews'));
              if (!s.hasData) return const LinearProgressIndicator();
              final rows = s.data as List;
              if (rows.isEmpty)
                return const Padding(
                    padding: EdgeInsets.symmetric(vertical: 16),
                    child: Text('No reviews yet'));
              return Column(children: [
                for (final r in rows)
                  Card(
                      child: Column(children: [
                    ListTile(
                        title: Text('${r['rating']} / 5 stars'),
                        subtitle: Text(r['comment']),
                        trailing: IconButton(
                            tooltip: 'Report review',
                            icon: const Icon(Icons.flag_outlined),
                            onPressed: () => report('review', r['id']))),
                    if (r['reply'] != null)
                      ListTile(
                          leading: const Icon(Icons.store_outlined),
                          title: const Text('Shop response'),
                          subtitle: Text(r['reply']['body']),
                          trailing: IconButton(
                              tooltip: 'Report response',
                              icon: const Icon(Icons.flag_outlined),
                              onPressed: () =>
                                  report('response', r['reply']['id']))),
                  ]))
              ]);
            }),
      ]));
}
