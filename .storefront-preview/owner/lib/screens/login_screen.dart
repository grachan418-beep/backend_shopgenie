import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart' as supabase;

import '../services/api_service.dart';
import '../services/auth_service.dart';
import '../theme/app_theme.dart';
import '../widgets/auth_panel.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  bool _isLoading = false;
  bool _obscurePassword = true;
  String? _errorMessage;
  bool _readRouteMessage = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_readRouteMessage) return;
    _readRouteMessage = true;
    final message = ModalRoute.of(context)?.settings.arguments;
    if (message is String) _errorMessage = message;
  }

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  String? _validateEmail(String? value) {
    final email = value?.trim() ?? '';
    if (email.isEmpty) return 'Enter your email address.';
    if (!RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$').hasMatch(email)) {
      return 'Enter a valid email address.';
    }
    return null;
  }

  Future<void> _signIn() async {
    if (_isLoading) return;
    if (!_formKey.currentState!.validate()) return;
    if (!AuthService().isSupabaseConfigured) return;
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });

    try {
      await AuthService().login(
        _emailController.text,
        _passwordController.text,
      );
    } catch (error) {
      if (!mounted) return;
      setState(() {
        if ((error is supabase.AuthException &&
                error.code == 'invalid_credentials') ||
            (error is ApiException && error.statusCode == 401)) {
          _errorMessage = 'Email or password could not be verified. If you '
              'created your account with Google, use Continue with Google.';
        } else {
          _errorMessage = error is supabase.AuthException
              ? error.message
              : error.toString();
        }
      });
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  Future<void> _googleSignIn() async {
    if (_isLoading) return;
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });
    try {
      await AuthService().signInWithGoogle();
    } catch (_) {
      if (mounted) {
        setState(
            () => _errorMessage = 'Google sign-in did not start. Try again.');
      }
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  Future<void> _showServerSettings() async {
    var backendUrl = ApiService().baseUrl;
    var isTesting = false;
    String? result;
    var testSucceeded = false;

    await showDialog<void>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (dialogContent, setDialogState) => AlertDialog(
          title: const Text('Django API server'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextFormField(
                initialValue: backendUrl,
                onChanged: (value) => backendUrl = value,
                enabled: !isTesting,
                keyboardType: TextInputType.url,
                decoration: const InputDecoration(
                  labelText: 'Backend URL',
                  hintText: 'http://10.0.2.2:8000',
                ),
              ),
              if (result != null) ...[
                const SizedBox(height: 12),
                Text(
                  result!,
                  style: TextStyle(
                    color: testSucceeded
                        ? AppTheme.primaryGreen
                        : AppTheme.dangerRed,
                  ),
                ),
              ],
            ],
          ),
          actions: [
            TextButton(
              onPressed: isTesting ? null : () => Navigator.pop(dialogContext),
              child: const Text('Cancel'),
            ),
            TextButton(
              onPressed: isTesting
                  ? null
                  : () async {
                      setDialogState(() {
                        isTesting = true;
                        result = null;
                      });
                      try {
                        await ApiService().testConnection(backendUrl);
                        if (!dialogContent.mounted) return;
                        setDialogState(() {
                          result = 'Connection successful.';
                          testSucceeded = true;
                        });
                      } catch (error) {
                        if (!dialogContent.mounted) return;
                        setDialogState(() {
                          result = error.toString();
                          testSucceeded = false;
                          isTesting = false;
                        });
                      } finally {
                        if (dialogContent.mounted) {
                          setDialogState(() => isTesting = false);
                        }
                      }
                    },
              child: isTesting
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Text('Test'),
            ),
            FilledButton(
              onPressed: isTesting
                  ? null
                  : () async {
                      try {
                        setDialogState(() => isTesting = true);
                        await ApiService().setBaseUrl(backendUrl);
                        if (dialogContext.mounted) {
                          Navigator.pop(dialogContext);
                        }
                      } catch (error) {
                        if (!dialogContent.mounted) return;
                        setDialogState(() {
                          result = error.toString();
                          testSucceeded = false;
                          isTesting = false;
                        });
                      }
                    },
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return AuthPanel(
      title: 'Welcome back',
      subtitle: 'Sign in to manage your store and continue where you left off.',
      onBack: () => Navigator.pushNamedAndRemoveUntil(
        context,
        '/role-selection',
        (route) => false,
      ),
      trailing: IconButton(
        tooltip: 'Django API settings',
        onPressed: _showServerSettings,
        icon: const Icon(Icons.settings_ethernet_rounded),
      ),
      child: Form(
        key: _formKey,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (!AuthService().isSupabaseConfigured) ...[
              const _AuthMessage(
                message:
                    'Shop owner sign-in requires a configured Supabase project. Ask your administrator to check the app configuration.',
                isError: false,
              ),
              const SizedBox(height: 18),
            ],
            if (_errorMessage != null) ...[
              _AuthMessage(message: _errorMessage!, isError: true),
              const SizedBox(height: 18),
            ],
            TextFormField(
              controller: _emailController,
              autofocus: false,
              keyboardType: TextInputType.emailAddress,
              textInputAction: TextInputAction.next,
              autocorrect: false,
              decoration: const InputDecoration(
                labelText: 'Email address',
                prefixIcon: Icon(Icons.email_outlined),
              ),
              validator: _validateEmail,
            ),
            const SizedBox(height: 16),
            TextFormField(
              controller: _passwordController,
              obscureText: _obscurePassword,
              textInputAction: TextInputAction.done,
              onFieldSubmitted: (_) => _signIn(),
              decoration: InputDecoration(
                labelText: 'Password',
                prefixIcon: const Icon(Icons.lock_outline_rounded),
                suffixIcon: IconButton(
                  tooltip: _obscurePassword ? 'Show password' : 'Hide password',
                  onPressed: () =>
                      setState(() => _obscurePassword = !_obscurePassword),
                  icon: Icon(
                    _obscurePassword
                        ? Icons.visibility_outlined
                        : Icons.visibility_off_outlined,
                  ),
                ),
              ),
              validator: (value) => value == null || value.isEmpty
                  ? 'Enter your password.'
                  : null,
            ),
            Align(
              alignment: Alignment.centerRight,
              child: TextButton(
                onPressed: _isLoading
                    ? null
                    : () => Navigator.pushNamed(context, '/password-reset'),
                child: const Text('Forgot password?'),
              ),
            ),
            const SizedBox(height: 8),
            SizedBox(
              height: 52,
              child: FilledButton(
                onPressed: _isLoading ? null : _signIn,
                child: _isLoading
                    ? const SizedBox(
                        width: 22,
                        height: 22,
                        child: CircularProgressIndicator(
                          strokeWidth: 2,
                          color: Colors.white,
                        ),
                      )
                    : const Text('Sign in'),
              ),
            ),
            const SizedBox(height: 12),
            OutlinedButton(
              onPressed: _isLoading || !AuthService().isSupabaseConfigured
                  ? null
                  : _googleSignIn,
              child: const Text('Continue with Google'),
            ),
            const SizedBox(height: 20),
            Wrap(
              alignment: WrapAlignment.center,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                const Text(
                  "Don't have an account? ",
                  style: TextStyle(color: AppTheme.textMuted),
                ),
                TextButton(
                  onPressed: _isLoading
                      ? null
                      : () => Navigator.pushReplacementNamed(
                            context,
                            '/register',
                          ),
                  child: const Text('Create account'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _AuthMessage extends StatelessWidget {
  const _AuthMessage({required this.message, required this.isError});

  final String message;
  final bool isError;

  @override
  Widget build(BuildContext context) {
    final color = isError ? AppTheme.dangerRed : AppTheme.primaryGreen;
    return Container(
      padding: const EdgeInsets.all(13),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.08),
        border: Border.all(color: color.withValues(alpha: 0.22)),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            isError ? Icons.error_outline_rounded : Icons.check_circle_outline,
            color: color,
            size: 20,
          ),
          const SizedBox(width: 9),
          Expanded(
            child: Text(
              message,
              style: TextStyle(
                color: color,
                height: 1.4,
                fontSize: 13,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
