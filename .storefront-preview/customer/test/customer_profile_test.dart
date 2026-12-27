import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shopgenie/models/auth_models.dart';
import 'package:shopgenie/providers/auth_provider.dart';
import 'package:shopgenie/screens/edit_customer_profile_screen.dart';
import 'package:shopgenie/services/auth_api_service.dart';
import 'package:shopgenie/services/token_storage.dart';

class _FixtureAuth extends AuthProvider {
  _FixtureAuth(AuthApiService api)
      : super(apiService: api, tokenStorage: TokenStorage());

  int saves = 0;
  String? savedName;
  String? savedPhone;

  @override
  Future<void> saveCustomerProfile({
    required String fullName,
    required String phoneNumber,
  }) async {
    saves++;
    savedName = fullName;
    savedPhone = phoneNumber;
  }
}

void main() {
  testWidgets(
      'Google email is read-only; Cancel discards and Save submits edits',
      (tester) async {
    final api = AuthApiService();
    final auth = _FixtureAuth(api);
    addTearDown(api.close);
    addTearDown(auth.dispose);
    const user = AuthUser(
      id: 'fixture',
      username: 'customer_fixture',
      email: 'fixture@example.test',
      role: 'CUSTOMER',
      fullName: 'Google Name',
    );
    await tester.pumpWidget(ChangeNotifierProvider<AuthProvider>.value(
      value: auth,
      child: MaterialApp(
        home: Builder(
            builder: (context) => Scaffold(
                  body: TextButton(
                    onPressed: () => Navigator.push<bool>(
                        context,
                        MaterialPageRoute(
                          builder: (_) =>
                              const EditCustomerProfileScreen(user: user),
                        )),
                    child: const Text('Open editor'),
                  ),
                )),
      ),
    ));
    Future<void> open() async {
      await tester.tap(find.text('Open editor'));
      await tester.pumpAndSettle();
    }

    await open();
    expect(find.text('Google Name'), findsOneWidget);
    final email = tester
        .widgetList<EditableText>(find.byType(EditableText))
        .singleWhere(
            (field) => field.controller.text == 'fixture@example.test');
    expect(email.readOnly, isTrue);
    await tester.enterText(
        find.byKey(const ValueKey('customer-profile-name')), 'Discard Me');
    await tester.ensureVisible(find.text('Cancel'));
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(auth.saves, 0);
    await open();
    await tester.enterText(
        find.byKey(const ValueKey('customer-profile-name')), '');
    await tester.ensureVisible(find.text('Save Changes'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save Changes'));
    await tester.pumpAndSettle();
    expect(auth.saves, 0);
    expect(find.text('Enter your full name.'), findsOneWidget);
    await tester.enterText(
        find.byKey(const ValueKey('customer-profile-name')), 'Edited Name');
    await tester.enterText(
        find.byKey(const ValueKey('customer-profile-phone')), '9876543210');
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Save Changes'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save Changes'));
    await tester.pumpAndSettle();
    expect(auth.saves, 1);
    expect(auth.savedName, 'Edited Name');
    expect(auth.savedPhone, '9876543210');
    expect(find.text('Open editor'), findsOneWidget);
  });
}
