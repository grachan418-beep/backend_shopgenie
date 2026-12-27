import 'package:flutter/material.dart';
import 'theme/app_theme.dart';
import 'package:provider/provider.dart';
import 'models/store_item.dart';
import 'providers/auth_provider.dart';
import 'services/shop_service.dart';
import 'screens/shop_detail_screen.dart';
void main()async{WidgetsFlutterBinding.ensureInitialized();final binding=WidgetsBinding.instance;binding.ensureSemantics();
final StoreItem shop=await ShopService.fetchShopById('1');
runApp(MaterialApp(debugShowCheckedModeBanner:false,theme:AppTheme.lightTheme,home:ShopDetailScreen(store:shop,onBack:(){},onStartScan:(){},onAddToCart:(_){})));}
