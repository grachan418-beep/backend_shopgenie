import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shopgenie/models/user_role.dart';
import 'package:shopgenie/providers/auth_provider.dart';
import 'package:shopgenie/screens/profile_screen.dart';
import 'package:shopgenie/services/auth_api_service.dart';
import 'package:shopgenie/services/token_storage.dart';

void main() {
  testWidgets('opens the four Account & Activity screens as a guest',
      (tester) async {
    final api = AuthApiService();
    final auth = AuthProvider(apiService: api, tokenStorage: TokenStorage());
    addTearDown(api.close);
    addTearDown(auth.dispose);

    await tester.pumpWidget(
      ChangeNotifierProvider.value(
        value: auth,
        child: MaterialApp(
          home: ProfileScreen(
            userRole: UserRole.shopper,
            themeMode: ThemeMode.light,
            onRoleChanged: (_) {},
            onThemeModeChanged: (_) {},
            onLogin: () {},
            onRegister: () {},
          ),
        ),
      ),
    );

    await tester.scrollUntilVisible(find.text('Notifications'), 200);
    expect(find.text('My Orders'), findsNothing);
    expect(find.text('Payments'), findsNothing);

    for (final (title, message) in [
      ('Saved Products', 'Continue with Google'),
      ('Followed Shops', 'Continue with Google'),
      ('Saved Locations', 'Continue with Google'),
      ('Notifications', 'Sign in to view your notifications.'),
    ]) {
      await tester.ensureVisible(find.text(title));
      await tester.tap(find.text(title));
      await tester.pumpAndSettle();
      expect(find.text(message), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
    }
  });
}
