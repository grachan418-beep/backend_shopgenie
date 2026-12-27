import 'package:flutter/material.dart';

class ShopGenieLogo extends StatelessWidget {
  const ShopGenieLogo({super.key, this.size = 88});

  final double size;

  @override
  Widget build(BuildContext context) {
    return Image.asset(
      'assets/images/shopgenie_symbol.png',
      width: size,
      height: size,
      fit: BoxFit.contain,
      semanticLabel: 'ShopGenie',
    );
  }
}
