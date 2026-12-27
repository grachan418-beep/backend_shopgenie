import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../providers/auth_provider.dart';
import '../services/customer_api.dart';
import '../widgets/shopgenie_logo.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.onContinueAsGuest});

  final VoidCallback onContinueAsGuest;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  bool _waiting = false;
  String? _error;

  Future<void> _start() async {
    setState(() {
      _waiting = true;
      _error = null;
    });
    try {
      await CustomerApi().startGoogle();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _waiting = false;
        _error = error is CustomerApiException
            ? error.message
            : 'Google sign-in could not start. Try again.';
      });
    } finally {
      if (mounted && _waiting) setState(() => _waiting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final error = _error ?? context.watch<AuthProvider>().errorMessage;
    return Scaffold(
      appBar: AppBar(),
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 400),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Center(child: ShopGenieLogo()),
                const SizedBox(height: 20),
                Text('ShopGenie Customer',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.headlineSmall),
                const SizedBox(height: 12),
                const Text(
                    'Sign in to keep your personal lists and locations across devices.',
                    textAlign: TextAlign.center),
                if (error != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: Text(error,
                        textAlign: TextAlign.center,
                        style: TextStyle(
                            color: Theme.of(context).colorScheme.error)),
                  ),
                const SizedBox(height: 24),
                FilledButton(
                  onPressed: _waiting ? null : _start,
                  child: Text(
                      _waiting ? 'Opening Google…' : 'Continue with Google'),
                ),
                TextButton(
                    onPressed: widget.onContinueAsGuest,
                    child: const Text('Continue as Guest')),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
