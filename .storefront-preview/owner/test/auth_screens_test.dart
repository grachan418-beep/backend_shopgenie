import 'package:shared_preferences/shared_preferences.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shopgenie_flutter/screens/login_screen.dart';
import 'package:shopgenie_flutter/screens/otp_verification_screen.dart';
import 'package:shopgenie_flutter/screens/password_reset_screen.dart';
import 'package:shopgenie_flutter/screens/register_screen.dart';
import 'package:shopgenie_flutter/services/auth_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets(
      'server settings can close after editing without a disposed controller',
      (tester) async {
    await tester.pumpWidget(const MaterialApp(home: LoginScreen()));
    await tester.tap(find.byTooltip('Django API settings'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Backend URL'),
        'http://192.168.1.43:8000');
    await tester.tap(find.text('Cancel'));
    await tester.pump();
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('Django API server'), findsNothing);
  });

  test('Google signup intent survives service reads and is consumed once',
      () async {
    SharedPreferences.setMockInitialValues({
      'owner_google_oauth_intent': DateTime.now().millisecondsSinceEpoch,
    });
    expect(await AuthService().takeGoogleIntent(),
        OwnerGoogleIntent.createAccount);
    expect(await AuthService().takeGoogleIntent(), OwnerGoogleIntent.signIn);
  });

  test('Expired Google signup intent falls back to sign-in', () async {
    SharedPreferences.setMockInitialValues({
      'owner_google_oauth_intent': DateTime.now()
          .subtract(const Duration(hours: 1))
          .millisecondsSinceEpoch,
    });
    expect(await AuthService().takeGoogleIntent(), OwnerGoogleIntent.signIn);
  });

  test('Mobile number E.164 normalization', () {
    // Valid cases
    expect(AuthService.normalizeToE164('9876543210'), equals('+919876543210'));
    expect(
        AuthService.normalizeToE164('+919876543210'), equals('+919876543210'));
    expect(AuthService.normalizeToE164('+91 98765 43210'),
        equals('+919876543210'));
    expect(AuthService.normalizeToE164('09876543210'), equals('+919876543210'));
    expect(
        AuthService.normalizeToE164('919876543210'), equals('+919876543210'));
    expect(AuthService.normalizeToE164('98765-43210'), equals('+919876543210'));

    // Invalid cases requested
    expect(AuthService.normalizeToE164('987654321'), isNull); // 9 digits
    expect(AuthService.normalizeToE164('98765432100'), isNull); // 11 digits
    expect(AuthService.normalizeToE164('1234567890'),
        isNull); // Invalid Indian mobile prefix
    expect(AuthService.normalizeToE164('98765abc10'),
        isNull); // Alphabetic characters
    expect(AuthService.normalizeToE164(''), isNull); // Empty phone number
    expect(AuthService.normalizeToE164('   '), isNull);
  });

  test('Mobile number masking for privacy', () {
    expect(
        AuthService.maskPhoneNumber('+919876543210'), equals('+91 ******3210'));
    expect(AuthService.maskPhoneNumber('9876543210'), equals('******3210'));
  });

  test('Supabase configuration rejects template values', () {
    expect(
      AuthService.hasValidSupabaseConfiguration(
        'https://YOUR_PROJECT_REF.supabase.co',
        'YOUR_SUPABASE_ANON_KEY',
      ),
      isFalse,
    );
    expect(
      AuthService.hasValidSupabaseConfiguration(
        'https://project-ref.supabase.co',
        'public-anon-key',
      ),
      isTrue,
    );
  });

  testWidgets('login validates an email and required password', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: LoginScreen()),
    );

    await tester.ensureVisible(find.text('Sign in'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();

    expect(find.text('Enter your email address.'), findsOneWidget);
    expect(find.text('Enter your password.'), findsOneWidget);
  });

  testWidgets('login explains the required Supabase configuration',
      (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: LoginScreen()),
    );

    expect(
      find.text(
        'Shop owner sign-in requires a configured Supabase project. Ask your administrator to check the app configuration.',
      ),
      findsOneWidget,
    );
    expect(find.byType(CircularProgressIndicator), findsNothing);
  });

  testWidgets('registration validates email, password, and confirmation',
      (tester) async {
    tester.view.physicalSize = const Size(1000, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      const MaterialApp(home: RegisterScreen()),
    );

    final fields = find.byType(TextFormField);
    await tester.enterText(fields.at(0), 'Avery Owner');
    await tester.enterText(fields.at(1), 'Avery Market');
    await tester.enterText(fields.at(2), 'not-an-email');
    await tester.enterText(fields.at(4), 'short');
    await tester.enterText(fields.at(5), 'short');
    await tester.tap(find.text('Create account'));
    await tester.pumpAndSettle();

    expect(find.text('Enter a valid email address.'), findsOneWidget);
    expect(find.text('Use at least 8 characters.'), findsOneWidget);
  });

  testWidgets('registration validates names and mobile number', (tester) async {
    tester.view.physicalSize = const Size(1000, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      const MaterialApp(home: RegisterScreen()),
    );

    final fields = find.byType(TextFormField);
    await tester.enterText(fields.at(0), 'Avery123');
    await tester.enterText(fields.at(1), 'Avery Market 2');
    await tester.enterText(fields.at(2), 'avery@example.com');
    await tester.enterText(fields.at(3), '1234567890');
    await tester.enterText(fields.at(4), 'password123');
    await tester.enterText(fields.at(5), 'password123');
    await tester.tap(find.text('Create account'));
    await tester.pumpAndSettle();

    expect(find.text('Use letters and spaces only.'), findsNWidgets(2));
    expect(find.text('Enter a valid 10-digit mobile number.'), findsOneWidget);
  });

  testWidgets('password reset validates the recovery email', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: PasswordResetScreen()),
    );

    await tester.tap(find.text('Send reset link'));
    await tester.pumpAndSettle();

    expect(find.text('Enter your email address.'), findsOneWidget);
  });

  testWidgets('OTP verification screen renders masked phone and controls',
      (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: OtpVerificationScreen(
          fullName: 'Avery Owner',
          shopName: 'Avery Store',
          email: 'avery@example.com',
          phoneNumber: '+919876543210',
          password: 'password123',
        ),
      ),
    );

    expect(find.text('Verify your phone'), findsOneWidget);
    expect(
      find.text('Enter the 6-digit OTP code sent to +91 ******3210'),
      findsOneWidget,
    );
    expect(find.text('Verify OTP'), findsOneWidget);
    expect(find.text('Change mobile number'), findsOneWidget);
    expect(find.byType(TextFormField), findsOneWidget);

    // Tap verify without entering 6 digits
    await tester.tap(find.text('Verify OTP'));
    await tester.pumpAndSettle();
    expect(find.text('Enter the 6-digit verification code.'), findsOneWidget);

    // Verify countdown timer is visible
    expect(find.textContaining('Resend code in'), findsOneWidget);

    // Fast-forward 60 seconds to test timer expiry and 'Resend code' activation
    await tester.pump(const Duration(seconds: 61));
    await tester.pumpAndSettle();
    expect(find.text('Resend code'), findsOneWidget);
  });

  testWidgets('OTP verification screen change mobile number button pops',
      (tester) async {
    var popped = false;
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => TextButton(
            onPressed: () async {
              await Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => const OtpVerificationScreen(
                    fullName: 'Avery Owner',
                    shopName: 'Avery Store',
                    email: 'avery@example.com',
                    phoneNumber: '+919876543210',
                    password: 'password123',
                  ),
                ),
              );
              popped = true;
            },
            child: const Text('Open OTP'),
          ),
        ),
      ),
    );

    await tester.tap(find.text('Open OTP'));
    await tester.pumpAndSettle();
    expect(find.text('Verify your phone'), findsOneWidget);

    await tester.tap(find.text('Change mobile number'));
    await tester.pumpAndSettle();
    expect(popped, isTrue);
  });

  testWidgets('registration requires mobile number', (tester) async {
    tester.view.physicalSize = const Size(1000, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      const MaterialApp(home: RegisterScreen()),
    );

    final fields = find.byType(TextFormField);
    await tester.enterText(fields.at(0), 'Avery Owner');
    await tester.enterText(fields.at(1), 'Avery Store');
    await tester.enterText(fields.at(2), 'avery@example.com');
    // Leaving fields.at(3) mobile number empty
    await tester.enterText(fields.at(4), 'password123');
    await tester.enterText(fields.at(5), 'password123');

    await tester.tap(find.text('Create account'));
    await tester.pumpAndSettle();

    expect(find.text('Enter your mobile number.'), findsOneWidget);
  });

  testWidgets(
      'registration rejects invalid Indian mobile number lengths and prefixes',
      (tester) async {
    tester.view.physicalSize = const Size(1000, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      const MaterialApp(home: RegisterScreen()),
    );

    final fields = find.byType(TextFormField);
    await tester.enterText(fields.at(0), 'Avery Owner');
    await tester.enterText(fields.at(1), 'Avery Store');
    await tester.enterText(fields.at(2), 'avery@example.com');
    await tester.enterText(fields.at(4), 'password123');
    await tester.enterText(fields.at(5), 'password123');

    // Case 1: 9 digits (987654321)
    await tester.enterText(fields.at(3), '987654321');
    await tester.tap(find.text('Create account'));
    await tester.pumpAndSettle();
    expect(find.text('Enter a valid 10-digit mobile number.'), findsOneWidget);

    // Case 2: 11 digits (98765432100)
    await tester.enterText(fields.at(3), '98765432100');
    await tester.tap(find.text('Create account'));
    await tester.pumpAndSettle();
    expect(find.text('Enter a valid 10-digit mobile number.'), findsOneWidget);

    // Case 3: Invalid prefix (1234567890)
    await tester.enterText(fields.at(3), '1234567890');
    await tester.tap(find.text('Create account'));
    await tester.pumpAndSettle();
    expect(find.text('Enter a valid 10-digit mobile number.'), findsOneWidget);
  });
}
