import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:supabase_flutter/supabase_flutter.dart' as supabase;

import '../services/api_service.dart';
import '../services/auth_service.dart';
import '../theme/app_theme.dart';
import '../widgets/auth_panel.dart';

class RegisterScreen extends StatefulWidget {
  const RegisterScreen({super.key});

  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final _formKey = GlobalKey<FormState>();
  final _fullNameController = TextEditingController();
  final _shopNameController = TextEditingController();
  final _emailController = TextEditingController();
  final _phoneController = TextEditingController();
  final _passwordController = TextEditingController();
  final _confirmPasswordController = TextEditingController();

  bool _isLoading = false;
  bool _verificationPending = false;
  bool _obscurePassword = true;
  bool _obscureConfirmPassword = true;
  String? _errorMessage;
  String? _infoMessage;

  bool _googleRegistration = false;
  bool _confirmExistingOwner = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_googleRegistration &&
        ModalRoute.of(context)?.settings.arguments == 'google') {
      final email = AuthService().googleEmail;
      if (email != null) {
        _googleRegistration = true;
        _emailController.text = email;
        _fullNameController.text = AuthService().googleName ?? '';
      }
    }
  }

  Future<void> _googleSignIn() async {
    if (_isLoading) return;
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });
    try {
      await AuthService()
          .signInWithGoogle(intent: OwnerGoogleIntent.createAccount);
    } catch (_) {
      if (mounted) {
        setState(
            () => _errorMessage = 'Google sign-in did not start. Try again.');
      }
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  @override
  void dispose() {
    _fullNameController.dispose();
    _shopNameController.dispose();
    _emailController.dispose();
    _phoneController.dispose();
    _passwordController.dispose();
    _confirmPasswordController.dispose();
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

  String? _validateName(String? value, String fieldName) {
    final name = value?.trim() ?? '';
    if (name.isEmpty) return 'Enter your $fieldName.';
    if (!RegExp(r'^[\p{L}]+(?: +[\p{L}]+)*$', unicode: true).hasMatch(name)) {
      return 'Use letters and spaces only.';
    }
    return null;
  }

  String? _validatePhone(String? value) {
    final phone = value?.trim() ?? '';
    if (phone.isEmpty) return 'Enter your mobile number.';
    final normalized = AuthService.normalizeToE164(phone);
    if (normalized == null) {
      return 'Enter a valid 10-digit mobile number.';
    }
    return null;
  }

  String? _validatePassword(String? value) {
    if (value == null || value.isEmpty) return 'Create a password.';
    if (value.length < 8) return 'Use at least 8 characters.';
    return null;
  }

  Future<void> _register() async {
    if (!_formKey.currentState!.validate()) return;
    if (_isLoading) return;

    final normalizedPhone = AuthService.normalizeToE164(_phoneController.text);
    if (normalizedPhone == null) {
      setState(() {
        _errorMessage = 'Enter a valid 10-digit mobile number.';
      });
      return;
    }

    setState(() {
      _isLoading = true;
      _errorMessage = null;
      _infoMessage = null;
    });

    try {
      if (_googleRegistration) {
        await AuthService().completeGoogleOwnerRegistration(
          fullName: _fullNameController.text,
          shopName: _shopNameController.text,
          phone: normalizedPhone,
          existingPassword:
              _confirmExistingOwner ? _passwordController.text : null,
        );
        if (mounted) {
          Navigator.pushNamedAndRemoveUntil(
              context, '/dashboard', (_) => false);
        }
        return;
      }
      final response = await AuthService().register(
        fullName: _fullNameController.text,
        email: _emailController.text,
        password: _passwordController.text,
        shopName: _shopNameController.text,
        phoneNumber: normalizedPhone,
      );
      if (!mounted) return;
      if (response.access != null) return;
      setState(() {
        _verificationPending = true;
        _infoMessage =
            'We sent a confirmation link to ${_emailController.text.trim()}. Open it on this device to verify your email and activate your account.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        final data = error is ApiException ? error.data : null;
        final phoneErrors = data is Map ? data['phone_number'] : null;
        if (_googleRegistration &&
            phoneErrors is List &&
            phoneErrors.isNotEmpty &&
            phoneErrors.first is String) {
          _errorMessage = phoneErrors.first as String;
        } else if (_googleRegistration &&
            data is Map &&
            data['code'] == 'existing_owner_confirmation_required') {
          _errorMessage = _confirmExistingOwner
              ? 'That password did not match your existing owner account.'
              : 'A shop already exists for this email. Confirm your existing '
                  'ShopGenie owner password to link your Google sign-in.';
          _confirmExistingOwner = true;
          _passwordController.clear();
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

  Future<void> _resendConfirmation() async {
    setState(() {
      _isLoading = true;
      _errorMessage = null;
      _infoMessage = null;
    });
    try {
      await AuthService().resendSignupConfirmation(_emailController.text);
      if (!mounted) return;
      setState(() {
        _infoMessage =
            'A new confirmation email was sent. Check your inbox and spam folder.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _errorMessage =
            error is supabase.AuthException ? error.message : error.toString();
      });
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AuthPanel(
      title: _verificationPending ? 'Verify your email' : 'Create your account',
      subtitle: _verificationPending
          ? 'One quick step before you can sign in.'
          : 'Set up your owner profile and start managing your store.',
      onBack: () => Navigator.pushNamedAndRemoveUntil(
        context,
        '/role-selection',
        (route) => false,
      ),
      child: _verificationPending
          ? _buildVerificationNotice()
          : _buildRegistrationForm(),
    );
  }

  Widget _buildVerificationNotice() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_errorMessage != null) ...[
          _MessageBox(message: _errorMessage!, isError: true),
          const SizedBox(height: 16),
        ],
        if (_infoMessage != null) ...[
          _MessageBox(message: _infoMessage!, isError: false),
          const SizedBox(height: 18),
        ],
        SizedBox(
          height: 50,
          child: FilledButton(
            onPressed: _isLoading ? null : _resendConfirmation,
            child: _isLoading
                ? const SizedBox(
                    width: 21,
                    height: 21,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: Colors.white,
                    ),
                  )
                : const Text('Resend confirmation email'),
          ),
        ),
        const SizedBox(height: 12),
        TextButton(
          onPressed: _isLoading
              ? null
              : () => Navigator.pushNamedAndRemoveUntil(
                    context,
                    '/login',
                    (route) => false,
                  ),
          child: const Text('Back to sign in'),
        ),
      ],
    );
  }

  Widget _buildRegistrationForm() {
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_errorMessage != null) ...[
            _MessageBox(message: _errorMessage!, isError: true),
            const SizedBox(height: 16),
          ],
          TextFormField(
            controller: _fullNameController,
            textCapitalization: TextCapitalization.words,
            textInputAction: TextInputAction.next,
            decoration: const InputDecoration(
              labelText: 'Full name',
              prefixIcon: Icon(Icons.person_outline_rounded),
            ),
            validator: (value) => _validateName(value, 'full name'),
          ),
          const SizedBox(height: 14),
          TextFormField(
            controller: _shopNameController,
            textCapitalization: TextCapitalization.words,
            textInputAction: TextInputAction.next,
            decoration: const InputDecoration(
              labelText: 'Shop name',
              prefixIcon: Icon(Icons.store_outlined),
            ),
            validator: (value) => _validateName(value, 'shop name'),
          ),
          const SizedBox(height: 14),
          TextFormField(
            controller: _emailController,
            readOnly: _googleRegistration,
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.next,
            autocorrect: false,
            decoration: const InputDecoration(
              labelText: 'Email address',
              prefixIcon: Icon(Icons.email_outlined),
            ),
            validator: _validateEmail,
          ),
          const SizedBox(height: 14),
          TextFormField(
            controller: _phoneController,
            keyboardType: TextInputType.phone,
            textInputAction: TextInputAction.next,
            inputFormatters: [
              FilteringTextInputFormatter.allow(RegExp(r'[\d+\s-]')),
              LengthLimitingTextInputFormatter(16),
            ],
            decoration: const InputDecoration(
              labelText: 'Mobile number',
              prefixIcon: Icon(Icons.phone_outlined),
            ),
            validator: _validatePhone,
          ),
          if (_confirmExistingOwner) ...[
            const SizedBox(height: 14),
            TextFormField(
              controller: _passwordController,
              obscureText: true,
              decoration: const InputDecoration(
                labelText: 'Existing ShopGenie password',
                prefixIcon: Icon(Icons.lock_outline_rounded),
              ),
              validator: (value) => value == null || value.isEmpty
                  ? 'Enter your existing owner password.'
                  : null,
            ),
          ],
          if (!_googleRegistration) ...[
            const SizedBox(height: 14),
            TextFormField(
              controller: _passwordController,
              obscureText: _obscurePassword,
              textInputAction: TextInputAction.next,
              decoration: InputDecoration(
                labelText: 'Password',
                helperText: 'At least 8 characters',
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
              validator: _validatePassword,
            ),
            const SizedBox(height: 14),
            TextFormField(
              controller: _confirmPasswordController,
              obscureText: _obscureConfirmPassword,
              textInputAction: TextInputAction.done,
              onFieldSubmitted: (_) => _register(),
              decoration: InputDecoration(
                labelText: 'Confirm password',
                prefixIcon: const Icon(Icons.lock_outline_rounded),
                suffixIcon: IconButton(
                  tooltip: _obscureConfirmPassword
                      ? 'Show password'
                      : 'Hide password',
                  onPressed: () => setState(
                    () => _obscureConfirmPassword = !_obscureConfirmPassword,
                  ),
                  icon: Icon(
                    _obscureConfirmPassword
                        ? Icons.visibility_outlined
                        : Icons.visibility_off_outlined,
                  ),
                ),
              ),
              validator: (value) {
                if (value == null || value.isEmpty) {
                  return 'Confirm your password.';
                }
                if (value != _passwordController.text) {
                  return 'Passwords do not match.';
                }
                return null;
              },
            ),
          ],
          const SizedBox(height: 22),
          SizedBox(
            height: 52,
            child: FilledButton(
              onPressed: _isLoading ? null : _register,
              child: _isLoading
                  ? const SizedBox(
                      width: 21,
                      height: 21,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: Colors.white,
                      ),
                    )
                  : Text(_googleRegistration
                      ? 'Complete registration'
                      : 'Create account'),
            ),
          ),
          if (!_googleRegistration) ...[
            const SizedBox(height: 12),
            OutlinedButton(
              onPressed: _isLoading || !AuthService().isSupabaseConfigured
                  ? null
                  : _googleSignIn,
              child: const Text('Continue with Google'),
            ),
          ],
          const SizedBox(height: 16),
          Wrap(
            alignment: WrapAlignment.center,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              const Text(
                'Already have an account? ',
                style: TextStyle(color: AppTheme.textMuted),
              ),
              TextButton(
                onPressed: _isLoading
                    ? null
                    : () async {
                        if (_googleRegistration) await AuthService().logout();
                        if (context.mounted) {
                          Navigator.pushReplacementNamed(context, '/login');
                        }
                      },
                child: Text(
                    _googleRegistration ? 'Use another account' : 'Sign in'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _MessageBox extends StatelessWidget {
  const _MessageBox({required this.message, required this.isError});

  final String message;
  final bool isError;

  @override
  Widget build(BuildContext context) {
    final color = isError ? AppTheme.dangerRed : AppTheme.primaryGreen;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.08),
        border: Border.all(color: color.withValues(alpha: 0.22)),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            isError ? Icons.error_outline_rounded : Icons.mark_email_read,
            color: color,
            size: 20,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              message,
              style: TextStyle(color: color, height: 1.45, fontSize: 13),
            ),
          ),
        ],
      ),
    );
  }
}
