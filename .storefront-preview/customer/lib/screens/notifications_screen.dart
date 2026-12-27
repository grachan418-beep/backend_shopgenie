import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../providers/auth_provider.dart';
import '../services/customer_api.dart';
import 'customer_activity_screen.dart';

class NotificationsScreen extends StatelessWidget {
  const NotificationsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final user = auth.isAuthenticated ? auth.user : null;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          if (user != null)
            IconButton(
              tooltip: 'Notification preferences',
              icon: const Icon(Icons.settings_outlined),
              onPressed: () => Navigator.push(
                  context,
                  MaterialPageRoute<void>(
                    builder: (_) => const CustomerActivityScreen(
                        section: ActivitySection.preferences),
                  )),
            ),
        ],
      ),
      body: user == null
          ? const Center(child: Text('Sign in to view your notifications.'))
          : _Inbox(key: ValueKey(user.id), accountId: user.id),
    );
  }
}

class _Inbox extends StatefulWidget {
  const _Inbox({super.key, required this.accountId});
  final String accountId;

  @override
  State<_Inbox> createState() => _InboxState();
}

class _InboxState extends State<_Inbox> {
  late Future<({List<Map<String, dynamic>> items, bool hasNext})>
      _notifications;
  int _page = 1;

  @override
  void initState() {
    super.initState();
    _notifications = _load();
  }

  Future<({List<Map<String, dynamic>> items, bool hasNext})> _load() async {
    final auth = context.read<AuthProvider>();
    if (!auth.isAuthenticated || auth.user?.id != widget.accountId) {
      throw const _SignInRequired();
    }
    final dynamic data;
    try {
      data = await CustomerApi().request('/notifications/?page=$_page');
    } on CustomerApiException catch (error) {
      if (error.status == 401 || error.status == 403) {
        throw const _SignInRequired();
      }
      rethrow;
    }
    final items =
        data is List ? data : (data as Map<String, dynamic>)['results'] as List;
    return (
      items: items.cast<Map<String, dynamic>>(),
      hasNext: data is Map && data['next'] != null,
    );
  }

  void _openPage(int page) {
    setState(() {
      _page = page;
      _notifications = _load();
    });
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder(
      future: _notifications,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snapshot.hasError) {
          return Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    snapshot.error is _SignInRequired
                        ? 'Sign in again to view your notifications.'
                        : 'Could not load notifications. Check your connection and try again.',
                    textAlign: TextAlign.center,
                  ),
                  TextButton(
                      onPressed: () => _openPage(_page),
                      child: const Text('Retry')),
                ],
              ),
            ),
          );
        }
        final result = snapshot.requireData;
        final colors = Theme.of(context).colorScheme;
        return RefreshIndicator(
          onRefresh: () async {
            _openPage(1);
            try {
              await _notifications;
            } catch (_) {
              // FutureBuilder displays the request error.
            }
          },
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(16),
            children: [
              if (result.items.isEmpty)
                const Padding(
                  padding: EdgeInsets.all(24),
                  child: Center(child: Text('No notifications yet.')),
                ),
              for (final item in result.items)
                Card(
                  child: ListTile(
                    leading: Icon(
                      item['is_read'] == true
                          ? Icons.notifications_none_outlined
                          : Icons.notifications_active_outlined,
                      color: colors.primary,
                    ),
                    title: Text(item['title'] as String? ?? ''),
                    subtitle: Text(item['message'] as String? ?? ''),
                  ),
                ),
              if (_page > 1 || result.hasNext)
                Wrap(
                  alignment: WrapAlignment.center,
                  spacing: 12,
                  children: [
                    if (_page > 1)
                      TextButton(
                        onPressed: () => _openPage(_page - 1),
                        child: const Text('Previous'),
                      ),
                    if (result.hasNext)
                      TextButton(
                        onPressed: () => _openPage(_page + 1),
                        child: const Text('Next'),
                      ),
                  ],
                ),
            ],
          ),
        );
      },
    );
  }
}

class _SignInRequired implements Exception {
  const _SignInRequired();
}
