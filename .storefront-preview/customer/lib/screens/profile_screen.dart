import 'package:flutter/material.dart';
import '../widgets/shopgenie_logo.dart';
import 'package:provider/provider.dart';
import '../providers/auth_provider.dart';
import '../models/user_role.dart';
import '../theme/app_colors.dart';
import 'notifications_screen.dart';
import 'edit_customer_profile_screen.dart';
import 'customer_activity_screen.dart';

class ProfileScreen extends StatefulWidget {
  final UserRole userRole;
  final ValueChanged<UserRole> onRoleChanged;
  final ThemeMode themeMode;
  final ValueChanged<ThemeMode> onThemeModeChanged;
  final VoidCallback onLogin;
  final VoidCallback onRegister;
  final VoidCallback? onBack;
  final VoidCallback? onLogout;
  final ValueChanged<Map<String, dynamic>?>? onPreferredLocation;

  const ProfileScreen({
    super.key,
    required this.userRole,
    required this.onRoleChanged,
    required this.themeMode,
    required this.onThemeModeChanged,
    required this.onLogin,
    required this.onRegister,
    this.onBack,
    this.onLogout,
    this.onPreferredLocation,
  });

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  Future<void> _openEditProfile() async {
    final user = context.read<AuthProvider>().user;
    if (user == null || !user.profileEditable) return;
    final saved = await Navigator.of(context).push<bool>(MaterialPageRoute(
      builder: (_) => EditCustomerProfileScreen(user: user),
    ));
    if (mounted && saved == true) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Profile saved.')),
      );
    }
  }

  void _openActivity(ActivitySection section) {
    Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => CustomerActivityScreen(
        section: section,
        onPreferredLocation: widget.onPreferredLocation,
      ),
    ));
  }

  void _showLogoutDialog() {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
        title: const Text('Sign Out',
            style: TextStyle(fontWeight: FontWeight.bold)),
        content: const Text(
            'Are you sure you want to sign out of your ShopGenie account on this device?'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          ElevatedButton(
            style: ElevatedButton.styleFrom(
                backgroundColor: Colors.redAccent,
                foregroundColor: Colors.white),
            onPressed: () async {
              Navigator.pop(ctx);
              await context.read<AuthProvider>().logout();
              widget.onLogout?.call();
            },
            child: const Text('Sign Out'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final user = context.watch<AuthProvider>().user;
    final name = user == null
        ? 'Guest shopper'
        : (user.fullName.isNotEmpty ? user.fullName : 'ShopGenie customer');
    final email = user?.email ?? '';

    return Scaffold(
      backgroundColor:
          isDark ? AppColors.darkBackground : const Color(0xFFF8FAFC),
      appBar: AppBar(
        title: const Text('Account & Profile',
            style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
        elevation: 0,
        backgroundColor: isDark ? AppColors.darkSurface : Colors.white,
        actions: const [
          Center(
            child: Padding(
              padding: EdgeInsets.only(right: 16),
              child: Row(
                children: [
                  ShopGenieLogo(size: 24),
                  SizedBox(width: 4),
                  Text('ShopGenie Customer',
                      style: TextStyle(
                          color: Color(0xFF2563EB),
                          fontSize: 11,
                          fontWeight: FontWeight.bold)),
                ],
              ),
            ),
          ),
        ],
        leading: widget.onBack != null
            ? IconButton(
                icon: const Icon(Icons.arrow_back_rounded),
                onPressed: widget.onBack,
              )
            : null,
      ),
      body: ListView(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        children: [
          // =========================================================
          // 1. PROFILE HEADER CARD WITH CLEAN LOCAL SHOPPING BANNER
          // =========================================================
          Container(
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              color: isDark ? AppColors.darkSurface : Colors.white,
              borderRadius: BorderRadius.circular(24),
              border: Border.all(
                  color:
                      isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Clean Background / Banner
                Container(
                  height: 100,
                  width: double.infinity,
                  decoration: const BoxDecoration(
                    gradient: LinearGradient(
                      colors: [Color(0xFF2563EB), Color(0xFF4F46E5)],
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                    ),
                  ),
                  padding: const EdgeInsets.all(12),
                  child: Align(
                    alignment: Alignment.topLeft,
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 10, vertical: 4),
                      decoration: BoxDecoration(
                        color: Colors.black.withValues(alpha: 0.25),
                        borderRadius: BorderRadius.circular(16),
                      ),
                      child: const Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(Icons.auto_awesome_rounded,
                              color: Colors.amber, size: 14),
                          SizedBox(width: 4),
                          Text(
                            'Discover. Shop. Support Local.',
                            style: TextStyle(
                                color: Colors.white,
                                fontSize: 10,
                                fontWeight: FontWeight.bold),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),

                // User Info Body
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      // Avatar & Edit Profile Button
                      Transform.translate(
                        offset: const Offset(0, -28),
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          crossAxisAlignment: CrossAxisAlignment.end,
                          children: [
                            const CircleAvatar(
                              radius: 34,
                              backgroundColor: Color(0xFFECFDF5),
                              child: Icon(Icons.person_outline,
                                  color: Color(0xFF047857), size: 35),
                            ),
                            if (user?.profileEditable == true)
                              OutlinedButton.icon(
                                onPressed: _openEditProfile,
                                icon: const Icon(Icons.edit_outlined, size: 14),
                                label: const Text('Edit Profile',
                                    style: TextStyle(
                                        fontSize: 12,
                                        fontWeight: FontWeight.bold)),
                                style: OutlinedButton.styleFrom(
                                  foregroundColor: const Color(0xFF2563EB),
                                  backgroundColor: const Color(0xFFEFF6FF),
                                  side: const BorderSide(
                                      color: Color(0xFFBFDBFE)),
                                  shape: RoundedRectangleBorder(
                                      borderRadius: BorderRadius.circular(16)),
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 14, vertical: 8),
                                ),
                              ),
                          ],
                        ),
                      ),

                      // Name, Email, Phone
                      Transform.translate(
                        offset: const Offset(0, -14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              name,
                              style: const TextStyle(
                                fontWeight: FontWeight.bold,
                                fontSize: 18,
                              ),
                            ),
                            if (email.isNotEmpty) ...[
                              const SizedBox(height: 4),
                              Row(
                                children: [
                                  const Icon(
                                    Icons.email_outlined,
                                    size: 13,
                                    color: Colors.grey,
                                  ),
                                  const SizedBox(width: 4),
                                  Text(
                                    email,
                                    style: const TextStyle(
                                      fontSize: 11,
                                      color: Colors.grey,
                                    ),
                                  ),
                                ],
                              ),
                            ],
                            if (user != null &&
                                user.phoneNumber.isNotEmpty) ...[
                              const SizedBox(height: 4),
                              Row(
                                children: [
                                  const Icon(Icons.phone_outlined,
                                      size: 13, color: Colors.grey),
                                  const SizedBox(width: 4),
                                  Text(user.phoneNumber,
                                      style: const TextStyle(
                                          fontSize: 11, color: Colors.grey)),
                                ],
                              ),
                            ],
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),

          if (user == null) ...[
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: isDark ? AppColors.darkSurface : Colors.white,
                borderRadius: BorderRadius.circular(24),
                border: Border.all(
                  color:
                      isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0),
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Get more from ShopGenie',
                    style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Sign in with Google to save your activity across devices.',
                    style: TextStyle(
                      color:
                          theme.colorScheme.onSurface.withValues(alpha: 0.65),
                      fontSize: 13,
                    ),
                  ),
                  const SizedBox(height: 14),
                  FilledButton(
                    onPressed: widget.onLogin,
                    child: const Text('Continue with Google'),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 16),
          ],

          const Padding(
            padding: EdgeInsets.only(left: 4, bottom: 8),
            child: Text(
              'APPEARANCE',
              style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.bold,
                  color: Colors.grey,
                  letterSpacing: 0.8),
            ),
          ),
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: isDark ? AppColors.darkSurface : Colors.white,
              borderRadius: BorderRadius.circular(24),
              border: Border.all(
                  color:
                      isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Container(
                      width: 40,
                      height: 40,
                      decoration: BoxDecoration(
                        color: isDark
                            ? AppColors.darkSurfaceVariant
                            : const Color(0xFFEFF6FF),
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: Icon(
                        isDark
                            ? Icons.dark_mode_rounded
                            : Icons.light_mode_rounded,
                        color: const Color(0xFF2563EB),
                        size: 20,
                      ),
                    ),
                    const SizedBox(width: 12),
                    const Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Appearance',
                              style: TextStyle(
                                  fontWeight: FontWeight.bold, fontSize: 13)),
                          SizedBox(height: 2),
                          Text('Choose white or dark mode',
                              style:
                                  TextStyle(fontSize: 11, color: Colors.grey)),
                        ],
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                SizedBox(
                  width: double.infinity,
                  child: SegmentedButton<ThemeMode>(
                    segments: const [
                      ButtonSegment<ThemeMode>(
                        value: ThemeMode.light,
                        icon: Icon(Icons.light_mode_rounded),
                        label: Text('White mode'),
                      ),
                      ButtonSegment<ThemeMode>(
                        value: ThemeMode.dark,
                        icon: Icon(Icons.dark_mode_rounded),
                        label: Text('Dark mode'),
                      ),
                    ],
                    selected: {
                      widget.themeMode == ThemeMode.system
                          ? (isDark ? ThemeMode.dark : ThemeMode.light)
                          : widget.themeMode,
                    },
                    onSelectionChanged: (selection) {
                      widget.onThemeModeChanged(selection.first);
                    },
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),

          // =========================================================
          // 2. ACCOUNT SECTION (CLEAN ROUNDED CARDS)
          // =========================================================
          const Padding(
            padding: EdgeInsets.only(left: 4, bottom: 8),
            child: Text(
              'ACCOUNT & ACTIVITY',
              style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.bold,
                  color: Colors.grey,
                  letterSpacing: 0.8),
            ),
          ),
          Container(
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              color: isDark ? AppColors.darkSurface : Colors.white,
              borderRadius: BorderRadius.circular(24),
              border: Border.all(
                  color:
                      isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0)),
            ),
            child: Column(
              children: [
                _buildActionRow(
                  icon: Icons.bookmark_border_rounded,
                  iconBg: const Color(0xFFECFDF5),
                  iconColor: const Color(0xFF047857),
                  title: 'Saved Products',
                  subtitle: 'Keep track of products from local shops',
                  onTap: () => _openActivity(ActivitySection.products),
                ),
                Divider(
                    height: 1,
                    indent: 64,
                    endIndent: 16,
                    color: isDark
                        ? AppColors.darkBorder
                        : const Color(0xFFE2E8F0)),
                _buildActionRow(
                  icon: Icons.storefront_outlined,
                  iconBg: const Color(0xFFECFDF5),
                  iconColor: const Color(0xFF047857),
                  title: 'Followed Shops',
                  subtitle: 'Keep your favorite local shops in view',
                  onTap: () => _openActivity(ActivitySection.shops),
                ),
                Divider(
                    height: 1,
                    indent: 64,
                    endIndent: 16,
                    color: isDark
                        ? AppColors.darkBorder
                        : const Color(0xFFE2E8F0)),
                _buildActionRow(
                  icon: Icons.location_on_outlined,
                  iconBg: const Color(0xFFECFDF5),
                  iconColor: const Color(0xFF047857),
                  title: 'Saved Locations',
                  subtitle: 'Choose places for nearby shop discovery',
                  onTap: () => _openActivity(ActivitySection.locations),
                ),
                Divider(
                    height: 1,
                    indent: 64,
                    endIndent: 16,
                    color: isDark
                        ? AppColors.darkBorder
                        : const Color(0xFFE2E8F0)),
                _buildActionRow(
                  icon: Icons.notifications_none_rounded,
                  iconBg: const Color(0xFFECFDF5),
                  iconColor: const Color(0xFF047857),
                  title: 'Notifications',
                  subtitle: 'Read updates sent to your account',
                  onTap: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(
                        builder: (_) => const NotificationsScreen()),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),

          // =========================================================
          // 3. ACCOUNT MANAGEMENT
          // =========================================================
          const Padding(
            padding: EdgeInsets.only(left: 4, bottom: 8),
            child: Text(
              'ACCOUNT MANAGEMENT',
              style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.bold,
                  color: Colors.grey,
                  letterSpacing: 0.8),
            ),
          ),
          Container(
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              color: isDark ? AppColors.darkSurface : Colors.white,
              borderRadius: BorderRadius.circular(24),
              border: Border.all(
                  color:
                      isDark ? AppColors.darkBorder : const Color(0xFFE2E8F0)),
            ),
            child: Column(
              children: [
                _buildActionRow(
                  icon: Icons.delete_outline_rounded,
                  iconBg: const Color(0xFFFFF1F2),
                  iconColor: const Color(0xFFE11D48),
                  title: 'Delete Account',
                  subtitle: 'Permanently remove your account and data',
                  onTap: () {},
                ),
              ],
            ),
          ),
          const SizedBox(height: 24),

          // =========================================================
          // 5. BOTTOM SECTION
          // =========================================================
          if (user != null)
            OutlinedButton.icon(
              icon: const Icon(Icons.logout, size: 18),
              label: const Text('Sign Out',
                  style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13)),
              style: OutlinedButton.styleFrom(
                foregroundColor: Colors.redAccent,
                side: const BorderSide(color: Color(0xFFE2E8F0), width: 1.5),
                padding: const EdgeInsets.symmetric(vertical: 14),
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(18)),
              ),
              onPressed: _showLogoutDialog,
            ),
          const SizedBox(height: 14),

          const Center(
            child: Text(
              'ShopGenie customer account',
              style: TextStyle(fontSize: 12, color: Colors.grey),
            ),
          ),
          const SizedBox(height: 6),
          const Center(
            child: Text(
              'Thank you for supporting local businesses 💙',
              style: TextStyle(fontSize: 11, color: Colors.grey),
            ),
          ),
          const SizedBox(height: 24),
        ],
      ),
    );
  }

  Widget _buildActionRow({
    required IconData icon,
    required Color iconBg,
    required Color iconColor,
    required String title,
    required String subtitle,
    String? badge,
    required VoidCallback onTap,
  }) {
    return Material(
        type: MaterialType.transparency,
        child: ListTile(
          onTap: onTap,
          contentPadding:
              const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
          leading: Container(
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: iconBg,
              borderRadius: BorderRadius.circular(14),
            ),
            child: Icon(icon, color: iconColor, size: 20),
          ),
          title: Text(title,
              style:
                  const TextStyle(fontWeight: FontWeight.bold, fontSize: 13)),
          subtitle: Text(subtitle,
              style: const TextStyle(fontSize: 11, color: Colors.grey)),
          trailing: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (badge != null) ...[
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                  decoration: BoxDecoration(
                    color: iconBg,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    badge,
                    style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.bold,
                        color: iconColor),
                  ),
                ),
                const SizedBox(width: 6),
              ],
              const Icon(Icons.chevron_right_rounded,
                  size: 20, color: Colors.grey),
            ],
          ),
        ));
  }
}
