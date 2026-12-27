import 'package:flutter/material.dart';

class ShopStatusBanner extends StatelessWidget {
  final String? status;
  final String? rejectionReason;
  final VoidCallback onEditDetails;
  final VoidCallback onResubmit;
  final bool isLoading;
  final String? errorMessage;
  final VoidCallback onRetry;

  const ShopStatusBanner({
    Key? key,
    required this.status,
    required this.rejectionReason,
    required this.onEditDetails,
    required this.onResubmit,
    required this.isLoading,
    required this.errorMessage,
    required this.onRetry,
  }) : super(key: key);

  @override
  Widget build(BuildContext context) {
    // Error message takes precedence
    if (errorMessage != null) {
      return Card(
        color: const Color(0xFFFFF8E1),
        child: ListTile(
          leading: const Icon(Icons.error_outline, color: Color(0xFFF44336)),
          title: Text(errorMessage!),
          trailing: TextButton(onPressed: onRetry, child: const Text('Retry')),
        ),
      );
    }

    switch (status?.toUpperCase()) {
      case 'PENDING':
      case 'DRAFT':
        return Card(
          color: const Color(0xFFFFF8E1),
          child: ListTile(
            leading: const Icon(Icons.hourglass_top, color: Color(0xFFF57F17)),
            title: const Text('Your shop is waiting for admin approval.'),
            subtitle: const Text('It is not visible to customers yet.'),
          ),
        );
      case 'SUSPENDED':
        if (rejectionReason != null && rejectionReason!.isNotEmpty) {
          return Card(
            color: const Color(0xFFFFE5E5),
            child: ListTile(
              leading: const Icon(Icons.block, color: Color(0xFFD32F2F)),
              title: const Text('Shop rejected'),
              subtitle: Text(rejectionReason!),
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  TextButton(
                    onPressed: isLoading ? null : onEditDetails,
                    child: const Text('Edit details'),
                  ),
                  TextButton(
                    onPressed: isLoading ? null : onResubmit,
                    child: const Text('Resubmit for approval'),
                  ),
                ],
              ),
            ),
          );
        } else {
          return Card(
            color: const Color(0xFFFFE5E5),
            child: ListTile(
              leading: const Icon(Icons.block, color: Color(0xFFD32F2F)),
              title: const Text('Your shop was suspended.'),
              subtitle: const Text('Contact support.'),
            ),
          );
        }
      case 'PUBLISHED':
      default:
        return const SizedBox.shrink();
    }
  }
}

