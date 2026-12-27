import 'storefront_offer_editor.dart';
import 'package:flutter/material.dart';
import '../services/api_service.dart';
import '../theme/app_theme.dart';

class FeedManagementScreen extends StatefulWidget {
  const FeedManagementScreen({super.key});

  @override
  State<FeedManagementScreen> createState() => _FeedManagementScreenState();
}

class _FeedManagementScreenState extends State<FeedManagementScreen>
    with SingleTickerProviderStateMixin {
  final ApiService _api = ApiService();
  late final TabController _tabController;
  List<Map<String, dynamic>> _announcements = [];
  List<Map<String, dynamic>> _offers = [];
  bool _isLoading = true;
  String? _errorMessage;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 2, vsync: this);
    _loadItems();
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  Future<void> _loadItems() async {
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });
    try {
      final responses = await Future.wait([
        _fetchAll('/api/announcements/', 'feed posts'),
        _fetchAll('/api/offers/', 'flash offers'),
      ]);
      if (!mounted) return;
      setState(() {
        _announcements = responses[0];
        _offers = responses[1];
        _isLoading = false;
      });
    } on ApiException catch (error) {
      if (!mounted) return;
      setState(() {
        _errorMessage = error.message;
        _isLoading = false;
      });
    }
  }

  List<Map<String, dynamic>> _readResults(dynamic response, String label) {
    final results =
        response is Map<String, dynamic> ? response['results'] : response;
    if (results is! List ||
        results.any((item) => item is! Map<String, dynamic>)) {
      throw ApiException('The server returned an invalid $label list.');
    }
    return results.cast<Map<String, dynamic>>();
  }

  Future<List<Map<String, dynamic>>> _fetchAll(
    String path,
    String label,
  ) async {
    final items = <Map<String, dynamic>>[];
    var page = 1;
    while (true) {
      final response = await _api.get(
        path,
        queryParams: {'page': page},
        forceRefresh: true,
      );
      final pageItems = _readResults(response, label);
      items.addAll(pageItems);
      if (response is! Map<String, dynamic> ||
          response['next'] == null ||
          pageItems.isEmpty) {
        return items;
      }
      page++;
    }
  }

  Future<bool> _hasShareableShopLocation() async {
    try {
      final response = await _api.get(
        '/api/shops/my_shop/',
        forceRefresh: true,
      );
      final hasCoordinates = response is Map<String, dynamic> &&
          response['latitude'] != null &&
          response['longitude'] != null;
      if (hasCoordinates && response['show_location'] == true) {
        return true;
      }
      if (!mounted) return false;
      final openSettings = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Set your shop location'),
          content: const Text(
            'Add your shop coordinates and turn on customer map visibility before publishing a local post or flash offer.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel'),
            ),
            ElevatedButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Set location'),
            ),
          ],
        ),
      );
      if (openSettings == true && mounted) {
        await Navigator.pushNamed(context, '/my_shop');
      }
      return false;
    } on ApiException catch (error) {
      _showMessage(error.message, isError: true);
      return false;
    }
  }

  Future<void> _createAnnouncement() async {
    if (!await _hasShareableShopLocation()) return;
    final titleController = TextEditingController();
    final contentController = TextEditingController();
    final formKey = GlobalKey<FormState>();
    final shouldCreate = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Create local feed post'),
        content: Form(
          key: formKey,
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextFormField(
                  controller: titleController,
                  maxLength: 200,
                  decoration: const InputDecoration(labelText: 'Post title'),
                  validator: (value) => value == null || value.trim().isEmpty
                      ? 'Enter a post title.'
                      : null,
                ),
                TextFormField(
                  controller: contentController,
                  maxLines: 4,
                  decoration: const InputDecoration(
                    labelText: 'What would you like to share?',
                    alignLabelWithHint: true,
                  ),
                  validator: (value) => value == null || value.trim().isEmpty
                      ? 'Enter post details.'
                      : null,
                ),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          ElevatedButton(
            onPressed: () {
              if (formKey.currentState!.validate()) {
                Navigator.pop(context, true);
              }
            },
            child: const Text('Publish post'),
          ),
        ],
      ),
    );
    if (shouldCreate == true) {
      try {
        await _api.post(
          '/api/announcements/',
          body: {
            'title': titleController.text.trim(),
            'content': contentController.text.trim(),
            'status': 'PUBLISHED',
          },
        );
        _showMessage('Local feed post published.');
        await _loadItems();
      } on ApiException catch (error) {
        _showMessage(error.message, isError: true);
      }
    }
    titleController.dispose();
    contentController.dispose();
  }

  Future<void> _createOffer([Map<String, dynamic>? offer]) async {
    final saved = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => StorefrontOfferEditor(offer:offer)));
    if (saved == true && mounted) await _loadItems();
  }

  Future<void> _updateAnnouncement(
    Map<String, dynamic> announcement,
  ) async {
    try {
      await _api.patch(
        '/api/announcements/${announcement['id']}/',
        body: {'status': 'ARCHIVED'},
      );
      _showMessage('Feed post archived.');
      await _loadItems();
    } on ApiException catch (error) {
      _showMessage(error.message, isError: true);
    }
  }

  void _showMessage(String message, {bool isError = false}) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: isError ? AppTheme.dangerRed : AppTheme.primaryGreen,
      ),
    );
  }

  void _createCurrentItem() {
    if (_tabController.index == 0) {
      _createAnnouncement();
    } else {
      _createOffer();
    }
  }

  @override
  Widget build(BuildContext context) {
    final isFeedTab = _tabController.index == 0;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Local Feed & Flash Offers'),
        bottom: TabBar(
          controller: _tabController,
          onTap: (_) => setState(() {}),
          tabs: const [
            Tab(text: 'Local Feed'),
            Tab(text: 'Flash Offers'),
          ],
        ),
        actions: [
          IconButton(
            tooltip: isFeedTab ? 'Create feed post' : 'Create flash offer',
            onPressed: _createCurrentItem,
            icon: const Icon(Icons.add_circle_outline),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _createCurrentItem,
        icon: const Icon(Icons.add),
        label: Text(isFeedTab ? 'New post' : 'New offer'),
      ),
      body: _isLoading
          ? const Center(
              child: CircularProgressIndicator(color: AppTheme.primaryGreen),
            )
          : _errorMessage != null
              ? _LoadError(
                  message: _errorMessage!,
                  onRetry: _loadItems,
                )
              : TabBarView(
                  controller: _tabController,
                  children: [
                    _AnnouncementList(
                      items: _announcements,
                      onArchive: _updateAnnouncement,
                      onRefresh: _loadItems,
                    ),
                    _OfferList(
                      items: _offers,
                      onToggle: _createOffer,
                      onRefresh: _loadItems,
                    ),
                  ],
                ),
    );
  }
}

class _AnnouncementList extends StatelessWidget {
  const _AnnouncementList({
    required this.items,
    required this.onArchive,
    required this.onRefresh,
  });

  final List<Map<String, dynamic>> items;
  final ValueChanged<Map<String, dynamic>> onArchive;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    if (items.isEmpty) {
      return _EmptyList(
        message: 'Your shop has not published a local feed post yet.',
        onRefresh: onRefresh,
      );
    }
    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView.builder(
        padding: const EdgeInsets.all(16),
        itemCount: items.length,
        itemBuilder: (context, index) {
          final item = items[index];
          final isArchived = item['status'] == 'ARCHIVED';
          return Card(
            margin: const EdgeInsets.only(bottom: 12),
            child: ListTile(
              contentPadding: const EdgeInsets.all(12),
              title: Text(
                item['title']?.toString() ?? 'Untitled post',
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  '${item['content'] ?? ''}\n\n${isArchived ? 'Archived' : 'Visible in customer Local Feed'}',
                ),
              ),
              isThreeLine: true,
              trailing: isArchived
                  ? const Icon(Icons.archive_outlined)
                  : IconButton(
                      tooltip: 'Archive post',
                      onPressed: () => onArchive(item),
                      icon: const Icon(Icons.archive_outlined),
                    ),
            ),
          );
        },
      ),
    );
  }
}

class _OfferList extends StatelessWidget {
  const _OfferList({
    required this.items,
    required this.onToggle,
    required this.onRefresh,
  });

  final List<Map<String, dynamic>> items;
  final ValueChanged<Map<String, dynamic>> onToggle;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    if (items.isEmpty) {
      return _EmptyList(
        message: 'Your shop has no flash offers yet.',
        onRefresh: onRefresh,
      );
    }
    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView.builder(
        padding: const EdgeInsets.all(16),
        itemCount: items.length,
        itemBuilder: (context, index) {
          final item = items[index];
          final state = item['state'] ?? 'disabled';
          return Card(
            margin: const EdgeInsets.only(bottom: 12),
            child: ListTile(
              contentPadding: const EdgeInsets.all(12),
              leading: const CircleAvatar(
                backgroundColor: Color(0xFFEDE7F6),
                child: Icon(Icons.local_offer_outlined, color: Colors.purple),
              ),
              title: Text(
                item['title']?.toString() ?? 'Untitled offer',
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  '${item['description'] ?? ''}\nEnds ${item['end_date'] ?? 'not set'}\n$state',
                ),
              ),
              isThreeLine: true,
              trailing: IconButton(
                tooltip: 'Edit offer',
                onPressed: () => onToggle(item),
                icon: Icon(
                  Icons.edit_outlined,
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

class _EmptyList extends StatelessWidget {
  const _EmptyList({required this.message, required this.onRefresh});

  final String message;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          const SizedBox(height: 180),
          const Icon(
            Icons.campaign_outlined,
            size: 48,
            color: AppTheme.textMuted,
          ),
          const SizedBox(height: 12),
          Center(
            child: Text(
              message,
              style: const TextStyle(color: AppTheme.textMuted),
              textAlign: TextAlign.center,
            ),
          ),
        ],
      ),
    );
  }
}

class _LoadError extends StatelessWidget {
  const _LoadError({required this.message, required this.onRetry});

  final String message;
  final Future<void> Function() onRetry;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(
              Icons.error_outline,
              color: AppTheme.dangerRed,
              size: 42,
            ),
            const SizedBox(height: 12),
            Text(message, textAlign: TextAlign.center),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: onRetry,
              icon: const Icon(Icons.refresh),
              label: const Text('Retry'),
            ),
          ],
        ),
      ),
    );
  }
}
