import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart' as supabase;

import '../models/auth_response.dart';
import '../models/user.dart';
import 'api_service.dart';

enum OwnerGoogleIntent { signIn, createAccount }

class AuthService {
  static const _googleIntentKey = 'owner_google_oauth_intent';
  static const _onboardingSubjectKey = 'owner_google_onboarding_subject';
  static final AuthService _instance = AuthService._internal();
  factory AuthService() => _instance;
  AuthService._internal();

  final ApiService _api = ApiService();
  supabase.SupabaseClient? _supabaseClient;
  supabase.SupabaseClient get _supabase {
    final client = _supabaseClient;
    if (client == null) {
      throw StateError(supabaseConfigurationMessage);
    }
    return client;
  }

  User? _currentUser;
  StreamSubscription<supabase.AuthState>? _authSubscription;
  bool _isPasswordRecovery = false;
  bool _handlingAuthRequest = false;
  VoidCallback? onAuthenticated;
  VoidCallback? onPasswordRecovery;

  static String get emailRedirectUri =>
      kIsWeb ? _webAuthRedirectUri : 'com.example.shopgenie://login-callback/';
  static String get passwordRedirectUri =>
      kIsWeb ? _webAuthRedirectUri : 'com.example.shopgenie://reset-password/';

  static String get _webAuthRedirectUri => Uri.base.resolve('/').toString();
  static const String supabaseConfigurationMessage =
      'Owner sign-in is not configured. Add your Supabase project URL and anon/publishable key to app/applet/.env, then restart the app.';

  static bool hasValidSupabaseConfiguration(String? url, String? key) {
    final projectUrl = url?.trim();
    final apiKey = key?.trim();
    if (projectUrl == null ||
        projectUrl.isEmpty ||
        apiKey == null ||
        apiKey.isEmpty) {
      return false;
    }
    final uri = Uri.tryParse(projectUrl);
    return uri != null &&
        (uri.scheme == 'https' || uri.scheme == 'http') &&
        uri.host.isNotEmpty &&
        !projectUrl.contains('YOUR_') &&
        !apiKey.contains('YOUR_');
  }

  bool get isSupabaseConfigured => _supabaseClient != null;

  void configureSupabaseClient(supabase.SupabaseClient client) {
    _supabaseClient = client;
  }

  User? get currentUser {
    return _currentUser;
  }

  bool get isLoggedIn =>
      _supabaseClient?.auth.currentSession != null || _api.isAuthenticated;
  bool get isPasswordRecovery => _isPasswordRecovery;

  bool get isWorkerSession =>
      const {'WORKER', 'SHOP_WORKER'}.contains(_api.sessionRole?.toUpperCase());

  Future<void> init() async {
    final hasPersistedOwnerSession =
        _api.sessionRole?.toUpperCase() == 'SHOP_OWNER' && _api.isAuthenticated;
    if (!isWorkerSession && !hasPersistedOwnerSession) {
      await _api.clearAuth();
    }

    final client = _supabaseClient;
    if (client == null) return;

    final session = client.auth.currentSession;
    if (session != null) {
      _api.setSupabaseAccessToken(session.accessToken);
      await _api.setSessionRole('SHOP_OWNER');
      _currentUser = _toAppUser(_supabase.auth.currentUser);
    }

    _authSubscription ??= client.auth.onAuthStateChange.listen((state) {
      final session = state.session;
      if (session != null) {
        _api.setSupabaseAccessToken(session.accessToken);
        unawaited(_api.setSessionRole('SHOP_OWNER'));
        _currentUser = _toAppUser(state.session?.user);
      }

      if (state.event == supabase.AuthChangeEvent.passwordRecovery) {
        unawaited(clearGoogleIntent());
        _isPasswordRecovery = true;
        onPasswordRecovery?.call();
      } else if (state.event == supabase.AuthChangeEvent.signedIn) {
        _isPasswordRecovery = false;
        if (!_handlingAuthRequest) onAuthenticated?.call();
      } else if (state.event == supabase.AuthChangeEvent.signedOut &&
          !isWorkerSession) {
        _currentUser = null;
        _isPasswordRecovery = false;
        unawaited(_api.clearAuth());
      }
    }, onError: (Object error) {
      if (error is supabase.AuthException && kIsWeb && _hasWebCallback) {
        _webCallbackError =
            'This email link could not be used. Open the latest link or request a new one.';
      }
    });
  }

  String? _webCallbackError;
  static bool get _hasWebCallback {
    final uri = Uri.base;
    final fragment = uri.fragment;
    return ['code', 'error', 'error_code', 'access_token'].any(
      (key) =>
          uri.queryParameters.containsKey(key) ||
          fragment.startsWith('$key=') ||
          fragment.contains('&$key='),
    );
  }

  String? takeWebCallbackError() {
    final uri = Uri.base;
    final hasError = kIsWeb &&
        (uri.queryParameters.containsKey('error') ||
            uri.queryParameters.containsKey('error_code') ||
            uri.fragment.startsWith('error=') ||
            uri.fragment.contains('&error_code='));
    final message = _webCallbackError ??
        (hasError
            ? 'This email link could not be used. Open the latest link or request a new one.'
            : null);
    _webCallbackError = null;
    return message;
  }

  User? _toAppUser(supabase.User? user) {
    if (user == null) return null;
    final metadata = user.userMetadata ?? const <String, dynamic>{};
    final fullName =
        metadata['full_name'] is String ? metadata['full_name'] as String : '';
    return User(
      id: 0,
      username: fullName,
      email: user.email ?? '',
      ownerName: fullName,
      role: 'SHOP_OWNER',
      isVerified: user.emailConfirmedAt != null,
    );
  }

  Future<User?> getCachedProfile() async {
    final profilePath =
        _api.isSupabaseSession ? '/api/profile/' : '/api/auth/me/';
    var response = await _api.readCachedResponse(
      'shop_profile',
      legacyPath: profilePath,
    );
    if (response == null) {
      final prefs = await SharedPreferences.getInstance();
      final legacyEntry = prefs.getString('sp_profile_cache');
      if (legacyEntry != null) {
        try {
          final decoded = jsonDecode(legacyEntry);
          if (decoded is Map<String, dynamic>) {
            final profile = decoded['data'] is Map<String, dynamic>
                ? decoded['data']
                : decoded;
            final savedAt = decoded['saved_at'] is int
                ? DateTime.fromMillisecondsSinceEpoch(
                    decoded['saved_at'] as int)
                : DateTime.now();
            await _api.writeCachedResponse(
              'shop_profile',
              profile,
              path: profilePath,
              savedAt: savedAt,
            );
            response = profile;
          }
        } on FormatException {
          // Ignore an unreadable legacy entry and continue with the network.
        }
      }
    }
    if (response is! Map<String, dynamic>) return null;

    final profile = response['user'] is Map<String, dynamic>
        ? response['user'] as Map<String, dynamic>
        : response;
    _currentUser = User.fromJson(profile);
    return _currentUser;
  }

  Future<DateTime?> getCachedProfileUpdatedAt() {
    final profilePath =
        _api.isSupabaseSession ? '/api/profile/' : '/api/auth/me/';
    return _api.readCachedResponseUpdatedAt(
      'shop_profile',
      legacyPath: profilePath,
    );
  }

  Future<Map<String, dynamic>?> getCachedSettings() async {
    final response = await _api.readCachedResponse('shop_settings');
    return response is Map<String, dynamic> ? response : null;
  }

  Future<DateTime?> getCachedSettingsUpdatedAt() =>
      _api.readCachedResponseUpdatedAt('shop_settings');

  Future<void> cacheSettings(Map<String, dynamic> settings) =>
      _api.writeCachedResponse('shop_settings', settings);

  String? get googleEmail {
    final user = _supabaseClient?.auth.currentUser;
    final metadata = user?.appMetadata;
    final providers = metadata?['providers'];
    if (metadata?['provider'] == 'google' ||
        (providers is List && providers.contains('google'))) {
      return user?.email;
    }
    return null;
  }

  String? get googleName {
    if (googleEmail == null) return null;
    final metadata = _supabase.auth.currentUser?.userMetadata;
    final value = metadata?['full_name'] ?? metadata?['name'];
    return value is String ? value.trim() : null;
  }

  Future<void> clearGoogleIntent() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_googleIntentKey);
    await prefs.remove(_onboardingSubjectKey);
  }

  Future<OwnerGoogleIntent> takeGoogleIntent() async {
    final prefs = await SharedPreferences.getInstance();
    final started = prefs.getInt(_googleIntentKey);
    final subject = _supabaseClient?.auth.currentUser?.id;
    final resuming =
        subject != null && subject == prefs.getString(_onboardingSubjectKey);
    await prefs.remove(_googleIntentKey);
    final age = started == null
        ? null
        : DateTime.now().millisecondsSinceEpoch - started;
    if (resuming ||
        (age != null &&
            age >= 0 &&
            age < const Duration(minutes: 10).inMilliseconds)) {
      return OwnerGoogleIntent.createAccount;
    }
    return OwnerGoogleIntent.signIn;
  }

  Future<void> rememberGoogleOnboarding() async {
    final subject = _supabase.auth.currentUser?.id;
    if (subject == null) return;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_onboardingSubjectKey, subject);
  }

  Future<void> signInWithGoogle(
      {OwnerGoogleIntent intent = OwnerGoogleIntent.signIn}) async {
    await clearGoogleIntent();
    final prefs = await SharedPreferences.getInstance();
    if (intent == OwnerGoogleIntent.createAccount) {
      await prefs.setInt(
          _googleIntentKey, DateTime.now().millisecondsSinceEpoch);
    }
    try {
      final launched = await _supabase.auth.signInWithOAuth(
        supabase.OAuthProvider.google,
        redirectTo: emailRedirectUri,
        queryParams: {'prompt': 'select_account'},
      );
      if (!launched) {
        throw ApiException('Could not open Google sign-in.');
      }
    } catch (_) {
      await clearGoogleIntent();
      rethrow;
    }
  }

  Future<bool> needsGoogleOwnerRegistration() async {
    if (googleEmail == null) return false;
    try {
      await _api.get('/api/profile/', forceRefresh: true);
      return false;
    } on ApiException catch (error) {
      final data = error.data;
      if (error.statusCode == 403 &&
          data is Map &&
          data['code'] == 'google_owner_registration_required') {
        return true;
      }
      rethrow;
    }
  }

  Future<void> completeGoogleOwnerRegistration({
    required String fullName,
    required String shopName,
    required String phone,
    String? existingPassword,
  }) async {
    await _api.post('/api/profile/', body: {
      'full_name': fullName.trim(),
      'shop_name': shopName.trim(),
      'phone_number': phone,
      if (existingPassword != null) 'existing_password': existingPassword,
    });
    await _api.clearGetCache();
    await clearGoogleIntent();
    await fetchProfile();
  }

  Future<AuthResponse> login(String email, String password) async {
    if (isWorkerSession) await _api.clearAuth();
    if (!isSupabaseConfigured) {
      return _loginWithDjango(email, password);
    }

    await clearGoogleIntent();
    _handlingAuthRequest = true;
    try {
      try {
        final response = await _supabase.auth.signInWithPassword(
          email: email.trim(),
          password: password,
        );
        final session = response.session;
        final user = response.user;
        if (session == null || user?.emailConfirmedAt == null) {
          await logout();
          throw const supabase.AuthException(
            'Confirm your email address before signing in.',
            code: 'email_not_confirmed',
          );
        }

        await _api.clearGetCache();
        _api.setSupabaseAccessToken(session.accessToken);
        await _api.setSessionRole('SHOP_OWNER');
        _currentUser = _toAppUser(user);
        await fetchProfile();
        onAuthenticated?.call();
        return AuthResponse(access: session.accessToken, user: _currentUser);
      } on supabase.AuthException catch (error) {
        if (kIsWeb || error.code == 'email_not_confirmed') rethrow;
        return await _loginWithDjango(email, password);
      }
    } finally {
      _handlingAuthRequest = false;
    }
  }

  Future<AuthResponse> _loginWithDjango(String email, String password) async {
    _handlingAuthRequest = true;
    try {
      final response = await _api.post(
        '/api/auth/login/',
        body: {
          'username': email.trim(),
          'password': password,
          'role': 'SHOP_OWNER',
        },
        requiresAuth: false,
      );
      if (response is! Map<String, dynamic>) {
        throw ApiException('The server returned an invalid sign-in response.');
      }

      final authResponse = AuthResponse.fromJson(response);
      if (authResponse.access == null ||
          authResponse.user?.role.toUpperCase() != 'SHOP_OWNER') {
        throw ApiException('The server did not start an owner session.');
      }

      await _api.clearGetCache();
      await _api.saveTokens(
        access: authResponse.access!,
        refresh: authResponse.refresh,
        role: 'SHOP_OWNER',
      );
      _currentUser = authResponse.user;
      await fetchProfile();
      onAuthenticated?.call();
      return AuthResponse(
        access: authResponse.access,
        refresh: authResponse.refresh,
        user: _currentUser,
      );
    } finally {
      _handlingAuthRequest = false;
    }
  }

  static String? normalizeToE164(String input) {
    final trimmed = input.trim();
    if (trimmed.isEmpty) return null;
    if (RegExp(r'[^\d+\s-]').hasMatch(trimmed)) return null;
    if (trimmed.contains('+') && !trimmed.startsWith('+')) return null;

    var digits = trimmed.replaceAll(RegExp(r'\D'), '');
    if (digits.startsWith('91') && digits.length == 12) {
      digits = digits.substring(2);
    } else if (digits.startsWith('0') && digits.length == 11) {
      digits = digits.substring(1);
    }
    if (digits.length == 10 && RegExp(r'^[6-9]\d{9}$').hasMatch(digits)) {
      return '+91$digits';
    }
    return null;
  }

  static String maskPhoneNumber(String phone) {
    final clean = phone.trim();
    if (clean.length < 4) return clean;
    final last4 = clean.substring(clean.length - 4);
    if (clean.startsWith('+91') && clean.length == 13) {
      return '+91 ******$last4';
    }
    return '******$last4';
  }

  Future<void> sendPhoneOtp(String phone) async {
    if (!isSupabaseConfigured) {
      throw StateError(supabaseConfigurationMessage);
    }
    _handlingAuthRequest = true;
    try {
      await _supabase.auth.signInWithOtp(
        phone: phone.trim(),
        channel: supabase.OtpChannel.sms,
      );
    } finally {
      _handlingAuthRequest = false;
    }
  }

  Future<void> verifyPhoneOtpAndCompleteRegistration({
    required String phone,
    required String otp,
    required String email,
    required String password,
    required String fullName,
    required String shopName,
  }) async {
    if (!isSupabaseConfigured) {
      throw StateError(supabaseConfigurationMessage);
    }
    _handlingAuthRequest = true;
    try {
      final response = await _supabase.auth.verifyOTP(
        phone: phone.trim(),
        token: otp.trim(),
        type: supabase.OtpType.sms,
      );
      final session = response.session;
      final user = response.user;
      if (session == null || user == null) {
        throw const supabase.AuthException(
          'Verification failed. Could not verify the mobile number.',
        );
      }

      await _supabase.auth.updateUser(
        supabase.UserAttributes(
          email: email.trim(),
          password: password,
          data: {
            'full_name': fullName.trim(),
            'shop_name': shopName.trim(),
            'phone_number': phone.trim(),
          },
        ),
        emailRedirectTo: emailRedirectUri,
      );

      // Sign out unconfirmed session so owner confirms email before dashboard access
      await _supabase.auth.signOut();
      await _api.clearAuth();
    } finally {
      _handlingAuthRequest = false;
    }
  }

  Future<AuthResponse> register({
    required String fullName,
    required String email,
    required String password,
    required String shopName,
    required String phoneNumber,
  }) async {
    if (!isSupabaseConfigured) {
      throw StateError(supabaseConfigurationMessage);
    }
    _handlingAuthRequest = true;
    try {
      final response = await _supabase.auth.signUp(
        email: email.trim(),
        password: password,
        emailRedirectTo: emailRedirectUri,
        data: {
          'full_name': fullName.trim(),
          'shop_name': shopName.trim(),
          if (phoneNumber.trim().isNotEmpty) 'phone_number': phoneNumber.trim(),
        },
      );

      final session = response.session;
      final user = response.user;
      if (session == null || user == null) {
        return AuthResponse(
          message:
              'Check your email for a confirmation link to finish creating your account.',
        );
      }

      await _api.clearGetCache();
      _api.setSupabaseAccessToken(session.accessToken);
      await _api.setSessionRole('SHOP_OWNER');
      _currentUser = _toAppUser(user);
      await fetchProfile();
      onAuthenticated?.call();
      return AuthResponse(access: session.accessToken, user: _currentUser);
    } finally {
      _handlingAuthRequest = false;
    }
  }

  Future<void> resendSignupConfirmation(String email) async {
    if (!isSupabaseConfigured) {
      throw StateError(supabaseConfigurationMessage);
    }
    try {
      await _supabase.auth.resend(
        type: supabase.OtpType.signup,
        email: email.trim(),
        emailRedirectTo: emailRedirectUri,
      );
    } catch (_) {
      try {
        await _supabase.auth.resend(
          type: supabase.OtpType.emailChange,
          email: email.trim(),
          emailRedirectTo: emailRedirectUri,
        );
      } catch (_) {
        rethrow;
      }
    }
  }

  Future<void> requestPasswordReset(String email) async {
    if (!isSupabaseConfigured) {
      throw StateError(supabaseConfigurationMessage);
    }
    await _supabase.auth.resetPasswordForEmail(
      email.trim(),
      redirectTo: passwordRedirectUri,
    );
  }

  Future<void> confirmPasswordReset({
    required String newPassword,
  }) async {
    if (!isSupabaseConfigured) {
      throw StateError(supabaseConfigurationMessage);
    }
    await _supabase.auth.updateUser(
      supabase.UserAttributes(password: newPassword),
    );
    await _supabase.auth.signOut();
    _isPasswordRecovery = false;
    await _api.clearAuth();
  }

  Future<void> updatePassword(String newPassword) async {
    if (!isSupabaseConfigured) {
      throw StateError(supabaseConfigurationMessage);
    }
    await _supabase.auth.updateUser(
      supabase.UserAttributes(password: newPassword),
    );
  }

  Future<AuthResponse> loginWorker(String name, String code) async {
    if (_supabaseClient?.auth.currentSession != null) {
      await _supabaseClient!.auth.signOut();
    }
    await _api.clearAuth();
    final response = await _api.post(
      '/api/auth/worker-login/',
      body: {'name': name.trim(), 'code': code.trim()},
      requiresAuth: false,
    );
    final authResponse =
        AuthResponse.fromJson(response as Map<String, dynamic>);
    if (authResponse.user?.role.toUpperCase() != 'SHOP_WORKER') {
      throw ApiException(
        'The server did not start a shopkeeper session.',
      );
    }
    if (authResponse.access != null) {
      await _api.saveTokens(
        access: authResponse.access!,
        refresh: authResponse.refresh,
        role: 'WORKER',
      );
      _currentUser = authResponse.user;
      await fetchProfile();
    }
    return authResponse;
  }

  Future<User?> fetchProfile() async {
    final path = _api.isSupabaseSession ? '/api/profile/' : '/api/auth/me/';
    final response = await _api.get(
      path,
      cacheKey: 'shop_profile',
    );
    if (response is! Map<String, dynamic>) {
      throw ApiException('The server returned an invalid profile response.');
    }
    _currentUser = User.fromJson(response);
    return _currentUser;
  }

  Future<Map<String, dynamic>> updateShopProfile(
    Map<String, dynamic> profile,
  ) async {
    // Existing method unchanged
    final response = await _api.patch(
      '/api/shops/my_shop/',
      body: profile,
    );
    if (response is! Map<String, dynamic>) {
      throw ApiException(
          'The server returned an invalid shop profile response.');
    }
    return response;
  }

  // New: fetch full my shop details (force refresh)
  Future<Map<String, dynamic>> fetchMyShop() async {
    final response = await _api.get(
      '/api/shops/my_shop/',
      cacheKey: 'owner_shop_details',
      forceRefresh: true,
    );
    if (response is! Map<String, dynamic>) {
      throw ApiException('Invalid shop response.');
    }
    return response;
  }

  // New: resubmit suspended shop for approval
  Future<Map<String, dynamic>> resubmitShop() async {
    final response = await _api.post('/api/shops/my_shop/resubmit/');
    if (response is! Map<String, dynamic>) {
      throw ApiException('Invalid resubmit response.');
    }
    return response;
  }

  Future<void> logout() async {
    await clearGoogleIntent();
    if (!isWorkerSession && _supabaseClient?.auth.currentSession != null) {
      await _supabase.auth.signOut();
    }
    _currentUser = null;
    await _api.clearAuth();
  }
}
