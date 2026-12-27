import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:mockito/annotations.dart';
import 'package:mockito/mockito.dart';

import 'package:shopgenie/models/auth_models.dart';
import 'package:shopgenie/providers/auth_provider.dart';
import 'package:shopgenie/services/auth_api_service.dart';
import 'package:shopgenie/services/token_storage.dart';

// Generate mocks
@GenerateMocks([AuthApiService, TokenStorage])
import 'auth_provider_test.mocks.dart';

class _CustomerTokenStorageMock extends MockTokenStorage {
  @override
  Future<void> clearCustomerToken() => super.noSuchMethod(
        Invocation.method(#clearCustomerToken, []),
        returnValue: Future<void>.value(),
      ) as Future<void>;
}

void main() {
  group('AuthProvider', () {
    late MockAuthApiService mockApiService;
    late _CustomerTokenStorageMock mockTokenStorage;
    late AuthProvider authProvider;

    setUp(() {
      mockApiService = MockAuthApiService();
      mockTokenStorage = _CustomerTokenStorageMock();
      when(mockTokenStorage.clearCustomerToken()).thenAnswer((_) async {});
      authProvider = AuthProvider(
        apiService: mockApiService,
        tokenStorage: mockTokenStorage,
      );
    });

    tearDown(() {
      authProvider.dispose();
    });

    // Helper to create a successful AuthResponse
    AuthResponse createAuthResponse({
      String userId = '1',
      String username = 'testuser',
      String email = 'test@example.com',
      String role = 'CUSTOMER',
      String access = 'access_token',
      String refresh = 'refresh_token',
    }) {
      return AuthResponse(
        tokens: AuthTokens(access: access, refresh: refresh),
        user: AuthUser(
          id: userId,
          username: username,
          email: email,
          role: role,
        ),
      );
    }

    group('Initial state', () {
      test('starts in initial state', () {
        expect(authProvider.state, AuthState.initial);
        expect(authProvider.user, isNull);
        expect(authProvider.errorMessage, isNull);
        expect(authProvider.isLoading, isFalse);
        expect(authProvider.isAuthenticated, isFalse);
        expect(authProvider.isOperationInProgress, isFalse);
      });
    });

    group('initialize()', () {
      test('sets unauthenticated when no tokens stored', () async {
        when(mockTokenStorage.getAccessToken()).thenAnswer((_) async => null);

        await authProvider.initialize();

        expect(authProvider.state, AuthState.unauthenticated);
        verify(mockTokenStorage.getAccessToken()).called(1);
      });

      test('sets authenticated when tokens exist', () async {
        when(mockTokenStorage.getAccessToken())
            .thenAnswer((_) async => 'access_token');
        when(mockApiService.fetchCurrentUser('access_token'))
            .thenAnswer((_) async => createAuthResponse().user);

        await authProvider.initialize();

        expect(authProvider.state, AuthState.authenticated);
        verify(mockTokenStorage.getAccessToken()).called(1);
      });

      test('reports an error when saved credentials cannot be read', () async {
        when(mockTokenStorage.getAccessToken())
            .thenThrow(Exception('Storage unavailable'));

        await authProvider.initialize();

        expect(authProvider.state, AuthState.error);
        expect(authProvider.isAuthenticated, isFalse);
        expect(authProvider.errorMessage, contains('Unable to restore'));
      });

      test('shows loading during initialization', () async {
        final completer = Completer<String?>();
        when(mockTokenStorage.getAccessToken())
            .thenAnswer((_) => completer.future);

        final initFuture = authProvider.initialize();

        expect(authProvider.state, AuthState.loading);
        expect(authProvider.isLoading, isTrue);

        completer.complete(null);
        await initFuture;

        expect(authProvider.state, AuthState.unauthenticated);
      });
    });

    group('login()', () {
      const username = 'testuser';
      const password = 'SecurePass123';
      const email = 'test@example.com';

      test('returns true and sets authenticated on success', () async {
        final response = createAuthResponse(
          username: username,
          email: email,
        );
        when(mockApiService.login(
                username: username, password: password, role: 'CUSTOMER'))
            .thenAnswer((_) async => response);
        when(mockTokenStorage.saveTokens(
                accessToken: anyNamed('accessToken'),
                refreshToken: anyNamed('refreshToken')))
            .thenAnswer((_) async => Future.value());

        final result = await authProvider.login(
            usernameOrEmail: username, password: password);

        expect(result, isTrue);
        expect(authProvider.state, AuthState.authenticated);
        expect(authProvider.user, isNotNull);
        expect(authProvider.user!.username, username);
        expect(authProvider.user!.email, email);
        verify(mockTokenStorage.saveTokens(
          accessToken: 'access_token',
          refreshToken: 'refresh_token',
        )).called(1);
      });

      test('returns false and sets error on AuthApiException', () async {
        when(mockApiService.login(
                username: username, password: password, role: 'CUSTOMER'))
            .thenThrow(
                AuthApiException('Invalid credentials', statusCode: 400));

        final result = await authProvider.login(
            usernameOrEmail: username, password: password);

        expect(result, isFalse);
        expect(authProvider.state, AuthState.error);
        expect(authProvider.errorMessage, 'Invalid credentials');
        expect(authProvider.user, isNull);
        verifyNever(mockTokenStorage.saveTokens(
          accessToken: anyNamed('accessToken'),
          refreshToken: anyNamed('refreshToken'),
        ));
      });

      test('returns false and sets error on generic exception', () async {
        when(mockApiService.login(
                username: username, password: password, role: 'CUSTOMER'))
            .thenThrow(Exception('Network error'));

        final result = await authProvider.login(
            usernameOrEmail: username, password: password);

        expect(result, isFalse);
        expect(authProvider.state, AuthState.error);
        expect(authProvider.errorMessage, contains('Login failed'));
      });

      test('shows operation in progress during login', () async {
        final completer = Completer<AuthResponse>();
        when(mockApiService.login(
                username: username, password: password, role: 'CUSTOMER'))
            .thenAnswer((_) => completer.future);

        final loginFuture =
            authProvider.login(usernameOrEmail: username, password: password);

        // Give time for the state to update
        await Future.delayed(Duration.zero);

        expect(authProvider.isOperationInProgress, isTrue);

        completer.complete(createAuthResponse());
        await loginFuture;

        expect(authProvider.isOperationInProgress, isFalse);
      });

      test('prevents duplicate submission', () async {
        final completer = Completer<AuthResponse>();
        when(mockApiService.login(
                username: username, password: password, role: 'CUSTOMER'))
            .thenAnswer((_) => completer.future);

        // Start first call, don't await it yet
        final firstCall =
            authProvider.login(usernameOrEmail: username, password: password);

        // Immediately try second call while first is in progress
        final secondCall =
            authProvider.login(usernameOrEmail: username, password: password);

        // Second call should be rejected immediately (returns false)
        final secondResult = await secondCall;
        expect(secondResult, isFalse);

        // Now complete the first call
        completer.complete(createAuthResponse());
        await firstCall;
      });

      test('resets loading state after success', () async {
        when(mockApiService.login(
                username: username, password: password, role: 'CUSTOMER'))
            .thenAnswer((_) async => createAuthResponse());
        when(mockTokenStorage.saveTokens(
                accessToken: anyNamed('accessToken'),
                refreshToken: anyNamed('refreshToken')))
            .thenAnswer((_) async => Future.value());

        await authProvider.login(usernameOrEmail: username, password: password);

        expect(authProvider.isLoading, isFalse);
        expect(authProvider.isOperationInProgress, isFalse);
      });

      test('resets loading state after failure', () async {
        when(mockApiService.login(
                username: username, password: password, role: 'CUSTOMER'))
            .thenThrow(AuthApiException('Invalid credentials'));

        await authProvider.login(usernameOrEmail: username, password: password);

        expect(authProvider.isLoading, isFalse);
        expect(authProvider.isOperationInProgress, isFalse);
      });
    });

    group('registerCustomer()', () {
      const username = 'newcustomer';
      const email = 'new@example.com';
      const password = 'SecurePass123';
      const passwordConfirm = password;
      const captchaToken = 'test-captcha-token';

      test(
          'returns true and remains unauthenticated pending email verification',
          () async {
        when(mockApiService.registerCustomer(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          captchaToken: captchaToken,
        )).thenAnswer((_) async {});

        final result = await authProvider.registerCustomer(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          captchaToken: captchaToken,
        );

        expect(result, isTrue);
        expect(authProvider.state, AuthState.unauthenticated);
        expect(authProvider.user, isNull);
        verifyNever(mockTokenStorage.saveTokens(
          accessToken: anyNamed('accessToken'),
          refreshToken: anyNamed('refreshToken'),
        ));
      });

      test('returns false and does not save tokens on failure', () async {
        when(mockApiService.registerCustomer(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          captchaToken: captchaToken,
        )).thenThrow(AuthApiException('Registration could not be completed.',
            statusCode: 400));

        final result = await authProvider.registerCustomer(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          captchaToken: captchaToken,
        );

        expect(result, isFalse);
        expect(authProvider.state, AuthState.error);
        expect(authProvider.user, isNull);
        verifyNever(mockTokenStorage.saveTokens(
          accessToken: anyNamed('accessToken'),
          refreshToken: anyNamed('refreshToken'),
        ));
      });

      test('prevents duplicate submission', () async {
        final completer = Completer<void>();
        when(mockApiService.registerCustomer(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          captchaToken: captchaToken,
        )).thenAnswer((_) => completer.future);

        final firstCall = authProvider.registerCustomer(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          captchaToken: captchaToken,
        );
        final secondCall = authProvider.registerCustomer(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          captchaToken: captchaToken,
        );

        final secondResult = await secondCall;
        expect(secondResult, isFalse);

        completer.complete();
        await firstCall;
      });
    });

    group('registerOwner()', () {
      const username = 'newowner';
      const email = 'owner@example.com';
      const password = 'SecurePass123';
      const shopName = 'My New Shop';
      const passwordConfirm = password;
      const captchaToken = 'test-captcha-token';

      test(
          'returns true and remains unauthenticated pending email verification',
          () async {
        when(mockApiService.registerOwner(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          shopName: shopName,
          captchaToken: captchaToken,
        )).thenAnswer((_) async {});

        final result = await authProvider.registerOwner(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          shopName: shopName,
          captchaToken: captchaToken,
        );

        expect(result, isTrue);
        expect(authProvider.state, AuthState.unauthenticated);
        expect(authProvider.user, isNull);
        verifyNever(mockTokenStorage.saveTokens(
          accessToken: anyNamed('accessToken'),
          refreshToken: anyNamed('refreshToken'),
        ));
      });

      test('returns false and does not save tokens on failure', () async {
        when(mockApiService.registerOwner(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          shopName: shopName,
          captchaToken: captchaToken,
        )).thenThrow(AuthApiException('Registration could not be completed.',
            statusCode: 400));

        final result = await authProvider.registerOwner(
          username: username,
          email: email,
          password: password,
          passwordConfirm: passwordConfirm,
          shopName: shopName,
          captchaToken: captchaToken,
        );

        expect(result, isFalse);
        expect(authProvider.state, AuthState.error);
        verifyNever(mockTokenStorage.saveTokens(
          accessToken: anyNamed('accessToken'),
          refreshToken: anyNamed('refreshToken'),
        ));
      });
    });

    group('logout()', () {
      test('clears tokens and sets unauthenticated', () async {
        // First set up authenticated state
        when(mockTokenStorage.getAccessToken())
            .thenAnswer((_) async => 'access_token');
        when(mockApiService.fetchCurrentUser('access_token'))
            .thenAnswer((_) async => createAuthResponse().user);
        await authProvider.initialize();

        expect(authProvider.state, AuthState.authenticated);

        when(mockTokenStorage.clearTokens())
            .thenAnswer((_) async => Future.value());

        await authProvider.logout();

        expect(authProvider.state, AuthState.unauthenticated);
        expect(authProvider.user, isNull);
        verify(mockTokenStorage.clearTokens()).called(1);
        verify(mockTokenStorage.clearCustomerToken()).called(1);
      });

      test('works even when already unauthenticated', () async {
        when(mockTokenStorage.clearTokens())
            .thenAnswer((_) async => Future.value());

        await authProvider.logout();

        expect(authProvider.state, AuthState.unauthenticated);
        verify(mockTokenStorage.clearTokens()).called(1);
        verify(mockTokenStorage.clearCustomerToken()).called(1);
      });

      test('shows loading during logout', () async {
        final completer = Completer<void>();
        when(mockTokenStorage.clearTokens())
            .thenAnswer((_) => completer.future);

        final logoutFuture = authProvider.logout();

        expect(authProvider.isOperationInProgress, isTrue);

        completer.complete();
        await logoutFuture;

        expect(authProvider.isOperationInProgress, isFalse);
      });
    });

    group('clearError()', () {
      test('clears error message and resets state', () async {
        when(mockApiService.login(
                username: 'u', password: 'p', role: 'CUSTOMER'))
            .thenThrow(AuthApiException('Invalid credentials'));

        await authProvider.login(usernameOrEmail: 'u', password: 'p');

        expect(authProvider.state, AuthState.error);
        expect(authProvider.errorMessage, isNotNull);

        authProvider.clearError();

        expect(authProvider.errorMessage, isNull);
        expect(authProvider.state, AuthState.unauthenticated);
      });
    });

    group('State transitions', () {
      test('initialize -> unauthenticated -> login -> authenticated', () async {
        when(mockTokenStorage.getAccessToken()).thenAnswer((_) async => null);
        await authProvider.initialize();
        expect(authProvider.state, AuthState.unauthenticated);

        when(mockApiService.login(
                username: 'u', password: 'p', role: 'CUSTOMER'))
            .thenAnswer((_) async => createAuthResponse());
        when(mockTokenStorage.saveTokens(
                accessToken: anyNamed('accessToken'),
                refreshToken: anyNamed('refreshToken')))
            .thenAnswer((_) async => Future.value());

        await authProvider.login(usernameOrEmail: 'u', password: 'p');
        expect(authProvider.state, AuthState.authenticated);
        expect(authProvider.user, isNotNull);
      });

      test('authenticated -> logout -> unauthenticated', () async {
        when(mockTokenStorage.getAccessToken())
            .thenAnswer((_) async => 'access_token');
        when(mockApiService.fetchCurrentUser('access_token'))
            .thenAnswer((_) async => createAuthResponse().user);
        await authProvider.initialize();
        expect(authProvider.state, AuthState.authenticated);

        when(mockTokenStorage.clearTokens())
            .thenAnswer((_) async => Future.value());
        await authProvider.logout();

        expect(authProvider.state, AuthState.unauthenticated);
      });
    });
  });
}
