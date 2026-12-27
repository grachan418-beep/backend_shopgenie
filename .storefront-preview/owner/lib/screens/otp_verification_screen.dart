import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:supabase_flutter/supabase_flutter.dart' as supabase;

import '../services/auth_service.dart';
import '../theme/app_theme.dart';
import '../widgets/auth_panel.dart';

class RegistrationData {
  final String fullName;
  final String shopName;
  final String email;
  final String phoneNumber;
  final String password;

  const RegistrationData({
    required this.fullName,
    required this.shopName,
    required this.email,
    required this.phoneNumber,
    required this.password,
  });
}

class OtpVerificationScreen extends StatefulWidget {
  const OtpVerificationScreen({
    required this.fullName,
    required this.shopName,
    required this.email,
    required this.phoneNumber,
    required this.password,
    super.key,
  });

  factory OtpVerificationScreen.fromData(RegistrationData data, {Key? key}) {
    return OtpVerificationScreen(
      key: key,
      fullName: data.fullName,
      shopName: data.shopName,
      email: data.email,
      phoneNumber: data.phoneNumber,
      password: data.password,
    );
  }

  final String fullName;
  final String shopName;
  final String email;
  final String phoneNumber;
  final String password;

  @override
  State<OtpVerificationScreen> createState() => _OtpVerificationScreenState();
}

class _OtpVerificationScreenState extends State<OtpVerificationScreen> {
  final _otpController = TextEditingController();
  bool _isLoading = false;
  bool _isResending = false;
  String? _errorMessage;
  String? _infoMessage;
  int _secondsLeft = 60;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _startCountdown();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _otpController.dispose();
    super.dispose();
  }

  void _startCountdown() {
    _timer?.cancel();
    setState(() => _secondsLeft = 60);
    _timer = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (_secondsLeft <= 1) {
        timer.cancel();
        if (mounted) setState(() => _secondsLeft = 0);
      } else {
        if (mounted) setState(() => _secondsLeft--);
      }
    });
  }

  String _friendlyErrorMessage(Object error) {
    if (error is supabase.AuthException) {
      final msg = error.message.toLowerCase();
      if (msg.contains('expired') ||
          msg.contains('invalid') ||
          msg.contains('token')) {
        return 'The OTP is invalid or has expired. Please check the code or request a new one.';
      }
      if (msg.contains('rate') || msg.contains('too many')) {
        return 'Too many SMS attempts. Please wait a moment before trying again.';
      }
      if (msg.contains('already been registered') ||
          msg.contains('already exists')) {
        return 'This email address is already registered. Please sign in or use another email.';
      }
      if (msg.contains('phone_provider_disabled') ||
          msg.contains('unsupported phone provider')) {
        return 'Phone authentication is being configured. Please enable the Phone provider in the Supabase Dashboard.';
      }
      return error.message;
    }
    final text = error.toString();
    if (text.contains('SocketException') ||
        text.contains('network') ||
        text.contains('offline')) {
      return 'You appear to be offline. Please check your internet connection.';
    }
    return error.toString();
  }

  Future<void> _verifyOtp() async {
    final code = _otpController.text.trim();
    if (code.length != 6) {
      setState(() {
        _errorMessage = 'Enter the 6-digit verification code.';
      });
      return;
    }
    if (_isLoading) return;

    setState(() {
      _isLoading = true;
      _errorMessage = null;
      _infoMessage = null;
    });

    try {
      await AuthService().verifyPhoneOtpAndCompleteRegistration(
        phone: widget.phoneNumber,
        otp: code,
        email: widget.email,
        password: widget.password,
        fullName: widget.fullName,
        shopName: widget.shopName,
      );
      if (!mounted) return;
      Navigator.pop(context, true);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _errorMessage = _friendlyErrorMessage(error);
      });
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  Future<void> _resendOtp() async {
    if (_secondsLeft > 0 || _isResending || _isLoading) return;
    setState(() {
      _isResending = true;
      _errorMessage = null;
      _infoMessage = null;
    });

    try {
      await AuthService().sendPhoneOtp(widget.phoneNumber);
      if (!mounted) return;
      _startCountdown();
      setState(() {
        _infoMessage =
            'A new verification code was sent to ${AuthService.maskPhoneNumber(widget.phoneNumber)}.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _errorMessage = _friendlyErrorMessage(error);
      });
    } finally {
      if (mounted) setState(() => _isResending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final maskedPhone = AuthService.maskPhoneNumber(widget.phoneNumber);

    return AuthPanel(
      title: 'Verify your phone',
      subtitle: 'Enter the 6-digit OTP code sent to $maskedPhone',
      onBack: () => Navigator.pop(context, false),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_errorMessage != null) ...[
            _MessageBox(message: _errorMessage!, isError: true),
            const SizedBox(height: 16),
          ],
          if (_infoMessage != null) ...[
            _MessageBox(message: _infoMessage!, isError: false),
            const SizedBox(height: 16),
          ],
          TextFormField(
            controller: _otpController,
            keyboardType: TextInputType.number,
            textAlign: TextAlign.center,
            textInputAction: TextInputAction.done,
            maxLength: 6,
            autofocus: true,
            inputFormatters: [FilteringTextInputFormatter.digitsOnly],
            style: const TextStyle(
              fontSize: 24,
              fontWeight: FontWeight.w700,
              letterSpacing: 10,
              color: AppTheme.textDark,
            ),
            decoration: const InputDecoration(
              hintText: '••••••',
              hintStyle: TextStyle(
                fontSize: 22,
                letterSpacing: 8,
                color: AppTheme.borderLight,
              ),
              counterText: '',
              prefixIcon: Icon(Icons.password_rounded),
            ),
            onFieldSubmitted: (_) => _verifyOtp(),
          ),
          const SizedBox(height: 22),
          SizedBox(
            height: 52,
            child: FilledButton(
              onPressed: _isLoading ? null : _verifyOtp,
              child: _isLoading
                  ? const SizedBox(
                      width: 21,
                      height: 21,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: Colors.white,
                      ),
                    )
                  : const Text('Verify OTP'),
            ),
          ),
          const SizedBox(height: 16),
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              if (_secondsLeft > 0)
                Text(
                  'Resend code in ${_secondsLeft}s',
                  style: const TextStyle(
                    color: AppTheme.textMuted,
                    fontSize: 13,
                  ),
                )
              else
                TextButton(
                  onPressed: _isResending ? null : _resendOtp,
                  child: _isResending
                      ? const SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Text('Resend code'),
                ),
            ],
          ),
          const SizedBox(height: 8),
          TextButton(
            onPressed: _isLoading ? null : () => Navigator.pop(context, false),
            child: const Text('Change mobile number'),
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
            isError ? Icons.error_outline_rounded : Icons.check_circle_outline,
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

