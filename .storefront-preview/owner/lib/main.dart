import 'package:flutter/material.dart';
import 'package:flutter_dotenv/flutter_dotenv.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'models/invoice.dart';
import 'models/product.dart';
import 'models/scan_result.dart';
import 'screens/add_product_screen.dart';
import 'screens/billing_screen.dart';
import 'screens/dashboard_screen.dart';
import 'screens/edit_product_screen.dart';
import 'screens/feed_management_screen.dart';
import 'screens/inventory_screen.dart';
import 'screens/invoice_screen.dart';
import 'screens/login_screen.dart';
import 'screens/manual_selection_screen.dart';
import 'screens/product_details_screen.dart';
import 'screens/products_screen.dart';
import 'screens/otp_verification_screen.dart';
import 'screens/password_reset_screen.dart';
import 'screens/profile_screen.dart';
import 'screens/register_screen.dart';
import 'screens/role_selection_screen.dart';
import 'screens/scan_results_screen.dart';
import 'screens/scanning_screen.dart';
import 'screens/splash_screen.dart';
import 'screens/weight_entry_screen.dart';
import 'screens/worker_dashboard_screen.dart';
import 'screens/worker_inventory_screen.dart';
import 'screens/worker_login_screen.dart';
import 'screens/worker_management_screen.dart';
import 'services/api_service.dart';
import 'services/auth_service.dart';
import 'services/dev_auto_login.dart';
import 'services/theme_service.dart';
import 'theme/app_theme.dart';
import 'ui_preview_screen.dart';

final GlobalKey<NavigatorState> _appNavigatorKey = GlobalKey<NavigatorState>();

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await dotenv.load(fileName: '.env');
  final supabaseUrl = dotenv.env['SUPABASE_URL']?.trim();
  final supabaseAnonKey = dotenv.env['SUPABASE_ANON_KEY']?.trim();
  final supabaseConfigured = AuthService.hasValidSupabaseConfiguration(
    supabaseUrl,
    supabaseAnonKey,
  );
  if (supabaseConfigured) {
    await Supabase.initialize(
      url: supabaseUrl!,
      publishableKey: supabaseAnonKey!,
    );
    AuthService().configureSupabaseClient(Supabase.instance.client);
  }

  await ApiService().init();
  final djangoApiUrl = dotenv.env['DJANGO_API_URL']?.trim();
  if (ApiService.configuredBaseUrl.isEmpty &&
      djangoApiUrl != null &&
      djangoApiUrl.isNotEmpty) {
    await ApiService().setBaseUrl(djangoApiUrl);
  }
  if (supabaseConfigured) {
    ApiService().refreshSupabaseAccessToken = () async {
      final response = await Supabase.instance.client.auth.refreshSession();
      return response.session?.accessToken;
    };
  }
  var resolvingOwnerProfile = false;
  AuthService().onAuthenticated = () async {
    if (_appNavigatorKey.currentState == null || resolvingOwnerProfile) return;
    resolvingOwnerProfile = true;
    final googleEmail = AuthService().googleEmail;
    try {
      final register = await AuthService().needsGoogleOwnerRegistration();
      if (!AuthService().isLoggedIn ||
          AuthService().googleEmail != googleEmail ||
          AuthService().isPasswordRecovery) {
        return;
      }
      final auth = AuthService();
      final intent = googleEmail == null ? null : await auth.takeGoogleIntent();
      if (register && intent != OwnerGoogleIntent.createAccount) {
        await auth.logout();
        _appNavigatorKey.currentState?.pushNamedAndRemoveUntil(
          '/login',
          (_) => false,
          arguments:
              'No Owner account exists for this Google identity. Choose Create Account to register.',
        );
        return;
      }
      if (register) {
        await auth.rememberGoogleOnboarding();
      } else if (intent == OwnerGoogleIntent.createAccount) {
        await auth.clearGoogleIntent();
        final context = _appNavigatorKey.currentState?.overlay?.context;
        if (context == null || !context.mounted) return;
        final proceed = await showDialog<bool>(
          context: context,
          barrierDismissible: false,
          builder: (dialog) => AlertDialog(
            title: const Text('Owner account already exists'),
            content: const Text(
                'Continue to your existing ShopGenie Owner account.'),
            actions: [
              TextButton(
                  onPressed: () => Navigator.pop(dialog, false),
                  child: const Text('Cancel')),
              FilledButton(
                  onPressed: () => Navigator.pop(dialog, true),
                  child: const Text('Continue')),
            ],
          ),
        );
        if (proceed != true) {
          await auth.logout();
          _appNavigatorKey.currentState
              ?.pushNamedAndRemoveUntil('/login', (_) => false);
          return;
        }
      }
      _appNavigatorKey.currentState?.pushNamedAndRemoveUntil(
        register ? '/register' : '/dashboard',
        (route) => false,
        arguments: register ? 'google' : null,
      );
    } catch (error) {
      final status = error is ApiException ? error.statusCode : null;
      final message = switch (status) {
        401 => 'Your sign-in session could not be verified. Sign in again.',
        403 =>
          'This account cannot access ShopGenie Owner. Use the account linked to your shop.',
        _ =>
          'Could not load the owner profile. Check your connection and try again.',
      };
      _appNavigatorKey.currentState?.pushNamedAndRemoveUntil(
        '/login',
        (route) => false,
        arguments: message,
      );
    } finally {
      resolvingOwnerProfile = false;
    }
  };
  AuthService().onPasswordRecovery = () {
    _appNavigatorKey.currentState?.pushNamedAndRemoveUntil(
      '/password-reset',
      (route) => false,
    );
  };
  await AuthService().init();
  await ThemeService().init();
  ApiService().onAuthenticationExpired = () async {
    await AuthService().logout();
    _appNavigatorKey.currentState?.pushNamedAndRemoveUntil(
      DevAutoLogin.enabled ? '/' : '/role-selection',
      (route) => false,
    );
  };
  runApp(const ShopGenieApp());
  ApiService().startConnectionMonitoring();
}

class ShopGenieApp extends StatelessWidget {
  const ShopGenieApp({super.key});

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: ThemeService(),
      builder: (context, _) {
        return MaterialApp(
          navigatorKey: _appNavigatorKey,
          title: 'ShopGenie Owner',
          debugShowCheckedModeBanner: false,
          theme: AppTheme.lightTheme,
          darkTheme: AppTheme.darkTheme,
          themeMode: ThemeService().themeMode,
          builder: (context, child) {
            return ListenableBuilder(
              listenable: ApiService(),
              builder: (context, _) {
                return Column(
                  children: [
                    if (ApiService().isBackendAvailable == false)
                      const _OfflineBanner(),
                    Expanded(child: child ?? const SizedBox.shrink()),
                  ],
                );
              },
            );
          },
          initialRoute: '/',
          routes: {
            '/': (context) => const SplashScreen(),
            '/role-selection': (context) => const RoleSelectionScreen(),
            '/login': (context) => const LoginScreen(),
            '/worker-login': (context) => const WorkerLoginScreen(),
            '/worker-dashboard': (context) => const WorkerDashboardScreen(),
            '/worker-inventory': (context) => const WorkerInventoryScreen(),
            '/register': (context) => const RegisterScreen(),
            '/verify-otp': (context) {
              final args = ModalRoute.of(context)?.settings.arguments;
              if (args is RegistrationData) {
                return OtpVerificationScreen.fromData(args);
              }
              return const RegisterScreen();
            },
            '/password-reset': (context) => const PasswordResetScreen(),
            '/dashboard': (context) => const DashboardScreen(),
            '/ui_preview': (context) => const UiPreviewScreen(),
            '/billing': (context) => const BillingScreen(),
            '/products': (context) => const ProductsScreen(),
            '/product_detail': (context) {
              final product =
                  ModalRoute.of(context)!.settings.arguments as Product;
              return ProductDetailsScreen(product: product);
            },
            '/add_product': (context) => const AddProductScreen(),
            '/edit_product': (context) {
              final product =
                  ModalRoute.of(context)!.settings.arguments as Product;
              return EditProductScreen(product: product);
            },
            '/inventory': (context) => const InventoryScreen(),
            '/workers': (context) => const WorkerManagementScreen(),
            '/feed_management': (context) => const FeedManagementScreen(),
            '/scan': (context) => const ScanningScreen(),
            '/scan_results': (context) {
              final result =
                  ModalRoute.of(context)!.settings.arguments as ScanResult;
              return ScanResultsScreen(scanResult: result);
            },
            '/manual_selection': (context) => const ManualSelectionScreen(),
            '/weight_entry': (context) {
              final product =
                  ModalRoute.of(context)!.settings.arguments as Product;
              return WeightEntryScreen(product: product);
            },
            '/invoice': (context) {
              final invoice =
                  ModalRoute.of(context)?.settings.arguments as Invoice?;
              return InvoiceScreen(initialInvoice: invoice);
            },
            '/invoices': (context) => const InvoiceScreen(),
            '/profile': (context) => const ProfileScreen(),
            '/my_shop': (context) => const ProfileScreen(initialTab: 0),
            '/settings': (context) => const ProfileScreen(initialTab: 1),
          },
        );
      },
    );
  }
}

class _OfflineBanner extends StatelessWidget {
  const _OfflineBanner();

  @override
  Widget build(BuildContext context) {
    return Material(
      color: const Color(0xFFFFF3CD),
      child: SafeArea(
        bottom: false,
        child: SizedBox(
          width: double.infinity,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(
              children: [
                const Icon(
                  Icons.wifi_off_rounded,
                  size: 18,
                  color: Color(0xFF8A5A00),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    "You're offline — showing saved data.",
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(
                          color: const Color(0xFF6D4C00),
                          fontWeight: FontWeight.w600,
                        ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
