import 'dart:html' as html;
import 'package:flutter/material.dart';
import 'services/api_service.dart';
import 'screens/manage_storefront.dart';
import 'screens/storefront_offer_editor.dart';
import 'screens/storefront_reviews.dart';
import 'theme/app_theme.dart';
void main(){WidgetsFlutterBinding.ensureInitialized();WidgetsBinding.instance.ensureSemantics();
ApiService().setSupabaseAccessToken(html.window.sessionStorage['preview_owner']);
final page=Uri.base.queryParameters['screen'];
runApp(MaterialApp(debugShowCheckedModeBanner:false,theme:AppTheme.lightTheme,home:page=='offers'?const StorefrontOfferEditor():page=='reviews'?const StorefrontReviews():const ManageStorefront()));}
