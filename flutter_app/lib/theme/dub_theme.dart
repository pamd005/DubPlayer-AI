import 'package:flutter/material.dart';

class DubTheme {
  static const Color bg = Color(0xFF070A10);
  static const Color surface = Color(0xFF101622);
  static const Color surfaceElevated = Color(0xFF161F30);
  static const Color border = Color(0x2494A3B8);
  static const Color textPrimary = Color(0xFFEEF2FF);
  static const Color textMuted = Color(0xFF94A3B8);
  static const Color cyan = Color(0xFF22D3EE);
  static const Color indigo = Color(0xFF818CF8);
  static const Color emerald = Color(0xFF34D399);
  static const Color amber = Color(0xFFFBBF24);
  static const Color rose = Color(0xFFFB7185);

  static ThemeData dark() {
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      scaffoldBackgroundColor: bg,
      colorScheme: const ColorScheme.dark(
        primary: cyan,
        secondary: indigo,
        surface: surface,
        error: rose,
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: Colors.transparent,
        elevation: 0,
        centerTitle: false,
        titleTextStyle: TextStyle(
          color: textPrimary,
          fontSize: 20,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.3,
        ),
      ),
      cardTheme: CardThemeData(
        color: surface,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: const BorderSide(color: border),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: surfaceElevated,
        contentTextStyle: const TextStyle(color: textPrimary),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        behavior: SnackBarBehavior.floating,
      ),
    );
  }
}
