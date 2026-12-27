import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../providers/auth_provider.dart';
import '../services/customer_api.dart';

Future<void> performCustomerAction(
  BuildContext context, {
  required String resource,
  required String id,
  required int tab,
  int? quantity,
  String? query,
  String? shopId,
}) async {
  final auth = context.read<AuthProvider>();
  final data = <String, Object>{
    'resource': resource,
    'id': id,
    'tab': tab,
    if (query != null) 'query': query,
    if (shopId != null) 'shop': shopId,
    if (quantity != null) 'quantity': quantity,
  };
  final confirmed = auth.isAuthenticated ||
      await showDialog<bool>(
            context: context,
            builder: (dialog) => AlertDialog(
              title: const Text('Save to your account'),
              content: const Text(
                  'Continue with Google to keep this across devices.'),
              actions: [
                TextButton(
                    onPressed: () => Navigator.pop(dialog, false),
                    child: const Text('Continue as Guest')),
                FilledButton(
                    onPressed: () => Navigator.pop(dialog, true),
                    child: const Text('Continue with Google')),
              ],
            ),
          ) ==
          true;
  if (!confirmed || !context.mounted) return;
  try {
    if (!auth.isAuthenticated) {
      await CustomerApi().startGoogle(pending: data);
      return;
    }
    await applyCustomerAction(data);
    if (context.mounted)
      ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Saved to your account.')));
  } catch (error) {
    if (context.mounted)
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
        content: Text(error is CustomerApiException
            ? error.message
            : 'Could not save. Try again.'),
      ));
  }
}

Future<void> applyCustomerAction(Map<String, dynamic> data) async {
  final resource = data['resource'];
  final id = int.tryParse(data['id'].toString());
  if (!['saved-products', 'followed-shops', 'shopping-list']
          .contains(resource) ||
      id == null ||
      id <= 0) {
    throw const FormatException('Invalid saved action');
  }
  final api = CustomerApi();
  if (resource == 'shopping-list') {
    await api.request('/shopping-list/$id/',
        method: 'POST', body: {'quantity': data['quantity'] as int? ?? 1});
  } else {
    await api.request('/$resource/$id/', method: 'PUT');
  }
}
