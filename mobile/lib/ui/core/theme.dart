import 'package:flutter/material.dart';

/// Minimalist light theme for Chahia StockFlow mobile app.
class StockFlowTheme {
  static const Color ink = Color(0xFF0F172A);
  static const Color navy = Color(0xFF0F172A);
  static const Color emerald = Color(0xFF059669);
  static const Color emeraldSoft = Color(0xFFECFDF5);
  static const Color amber = Color(0xFFD97706);
  static const Color amberSoft = Color(0xFFFFFBEB);
  static const Color rose = Color(0xFFDC2626);
  static const Color roseSoft = Color(0xFFFEF2F2);
  static const Color sky = Color(0xFF0284C7);
  static const Color skySoft = Color(0xFFF0F9FF);
  static const Color slateBg = Color(0xFFF8FAFC);
  static const Color slateSurface = Color(0xFFFFFFFF);
  static const Color slateBorder = Color(0xFFE2E8F0);
  static const Color slateMuted = Color(0xFF64748B);

  static ThemeData buildTheme() {
    final scheme = ColorScheme.fromSeed(
      seedColor: emerald,
      brightness: Brightness.light,
      primary: emerald,
      secondary: navy,
      surface: slateSurface,
      error: rose,
    );

    return ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      scaffoldBackgroundColor: slateBg,
      appBarTheme: const AppBarTheme(
        backgroundColor: slateSurface,
        foregroundColor: ink,
        elevation: 0,
        scrolledUnderElevation: 0.5,
        surfaceTintColor: Colors.transparent,
        centerTitle: false,
        titleTextStyle: TextStyle(
          color: ink,
          fontSize: 17,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.2,
        ),
        shape: Border(
          bottom: BorderSide(color: slateBorder, width: 1),
        ),
      ),
      cardTheme: CardThemeData(
        color: slateSurface,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: slateBorder, width: 1),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: slateSurface,
        isDense: true,
        contentPadding:
            const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: slateBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: slateBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: emerald, width: 1.5),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: rose),
        ),
        labelStyle: const TextStyle(color: slateMuted, fontSize: 13),
        hintStyle: const TextStyle(color: Color(0xFF94A3B8), fontSize: 13),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: emerald,
          foregroundColor: Colors.white,
          minimumSize: const Size(0, 48),
          elevation: 0,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          textStyle: const TextStyle(
            fontWeight: FontWeight.w600,
            fontSize: 15,
            letterSpacing: -0.1,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: ink,
          backgroundColor: slateSurface,
          minimumSize: const Size(0, 46),
          side: const BorderSide(color: slateBorder),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          textStyle: const TextStyle(
            fontWeight: FontWeight.w600,
            fontSize: 14,
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: emerald,
          textStyle: const TextStyle(
            fontWeight: FontWeight.w600,
            fontSize: 13,
          ),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        height: 64,
        backgroundColor: slateSurface,
        surfaceTintColor: Colors.transparent,
        indicatorColor: emeraldSoft,
        labelTextStyle: WidgetStateProperty.resolveWith((states) {
          final selected = states.contains(WidgetState.selected);
          return TextStyle(
            fontSize: 11.5,
            fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
            color: selected ? emerald : slateMuted,
          );
        }),
        iconTheme: WidgetStateProperty.resolveWith((states) {
          final selected = states.contains(WidgetState.selected);
          return IconThemeData(
            size: 22,
            color: selected ? emerald : slateMuted,
          );
        }),
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        backgroundColor: ink,
        contentTextStyle: const TextStyle(color: Colors.white, fontSize: 13),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
      dividerTheme: const DividerThemeData(
        color: slateBorder,
        thickness: 1,
        space: 1,
      ),
    );
  }

  static ({String label, Color bg, Color fg}) statusMeta(String status) {
    return switch (status) {
      'draft' => (
          label: 'Brouillon',
          bg: const Color(0xFFF1F5F9),
          fg: const Color(0xFF475569),
        ),
      'processing' => (
          label: 'Analyse',
          bg: skySoft,
          fg: sky,
        ),
      'needs_correction' => (
          label: 'À vérifier',
          bg: amberSoft,
          fg: amber,
        ),
      'verified' => (
          label: 'Vérifié',
          bg: emeraldSoft,
          fg: emerald,
        ),
      'batched' => (
          label: 'Dans un lot',
          bg: skySoft,
          fg: sky,
        ),
      'awaiting_manager' || 'in_review' => (
          label: 'Chez le Chef',
          bg: amberSoft,
          fg: amber,
        ),
      'approved_for_sage' => (
          label: 'Approuvé',
          bg: emeraldSoft,
          fg: emerald,
        ),
      'preparing_in_sage' || 'preparing' => (
          label: 'Préparation Sage',
          bg: skySoft,
          fg: sky,
        ),
      'prepared_in_sage' || 'prepared' => (
          label: 'Prêt dans Sage',
          bg: emeraldSoft,
          fg: emerald,
        ),
      'registered_in_sage' || 'completed' => (
          label: 'Terminé',
          bg: emeraldSoft,
          fg: const Color(0xFF047857),
        ),
      'rejected' || 'failed' || 'partial_failure' => (
          label: switch (status) {
            'rejected' => 'Rejeté',
            'partial_failure' => 'Incomplet',
            _ => 'Échec',
          },
          bg: roseSoft,
          fg: rose,
        ),
      'open' => (
          label: 'Ouvert',
          bg: emeraldSoft,
          fg: emerald,
        ),
      _ => (
          label: status,
          bg: const Color(0xFFF1F5F9),
          fg: const Color(0xFF475569),
        ),
    };
  }
}

class StockFlowStatusBadge extends StatelessWidget {
  const StockFlowStatusBadge({super.key, required this.status});

  final String status;

  @override
  Widget build(BuildContext context) {
    final meta = StockFlowTheme.statusMeta(status);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
      decoration: BoxDecoration(
        color: meta.bg,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        meta.label,
        style: TextStyle(
          color: meta.fg,
          fontSize: 11.5,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

/// Converts raw exceptions into concise French messages for operators.
String formatFriendlyError(Object error) {
  final raw = error.toString().replaceFirst('ApiException: ', '');
  final lower = raw.toLowerCase();
  if (lower.contains('timeoutexception') || lower.contains('timed out')) {
    return 'Délai dépassé — vérifiez le réseau ou utilisez la saisie directe.';
  }
  if (lower.contains('socketexception') ||
      lower.contains('connection refused') ||
      lower.contains('clientexception') ||
      lower.contains('failed host lookup')) {
    return 'Serveur inaccessible — photo gardée pour réessayer plus tard.';
  }
  if (lower.contains('session expired') || lower.contains('401')) {
    return 'Session expirée — veuillez vous reconnecter.';
  }
  if (raw.length > 140) {
    return '${raw.substring(0, 140)}…';
  }
  return raw;
}
