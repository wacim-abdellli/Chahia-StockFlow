import 'package:flutter/material.dart';

/// Industrial Precision theme for Chahia StockFlow mobile warehouse operators.
ThemeData buildStockFlowTheme() {
  const slateDark = Color(0xFF0F172A);
  const emeraldPrimary = Color(0xFF047857);
  const cobaltAccent = Color(0xFF1D4ED8);
  const surfaceBg = Color(0xFFF1F5F9);
  const borderColor = Color(0xFFCBD5E1);

  final scheme = ColorScheme.fromSeed(
    seedColor: emeraldPrimary,
    primary: emeraldPrimary,
    secondary: cobaltAccent,
    surface: Colors.white,
    error: const Color(0xFFDC2626),
    brightness: Brightness.light,
  );

  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: surfaceBg,
    appBarTheme: const AppBarTheme(
      backgroundColor: slateDark,
      foregroundColor: Colors.white,
      elevation: 0,
      centerTitle: false,
      titleTextStyle: TextStyle(
        color: Colors.white,
        fontSize: 18,
        fontWeight: FontWeight.w700,
        letterSpacing: -0.2,
      ),
    ),
    cardTheme: CardThemeData(
      elevation: 0,
      color: Colors.white,
      margin: const EdgeInsets.symmetric(vertical: 5),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: borderColor, width: 1.2),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(0, 52),
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(0, 50),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        side: const BorderSide(color: borderColor, width: 1.4),
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Colors.white,
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: borderColor),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: borderColor),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: emeraldPrimary, width: 2),
      ),
    ),
    navigationBarTheme: const NavigationBarThemeData(
      backgroundColor: Colors.white,
      indicatorColor: Color(0xFFD1FAE5),
      elevation: 3,
      height: 68,
    ),
    snackBarTheme: const SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
    ),
  );
}

/// Consistent French label + color + icon pill across documents, batches, and queue.
class StockFlowStatusBadge extends StatelessWidget {
  const StockFlowStatusBadge({super.key, required this.status});

  final String status;

  @override
  Widget build(BuildContext context) {
    final spec = _statusSpec(status);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: spec.bg,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: spec.fg.withValues(alpha: 0.3)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(spec.icon, size: 13, color: spec.fg),
          const SizedBox(width: 5),
          Text(
            spec.label,
            style: TextStyle(
              color: spec.fg,
              fontSize: 12,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    );
  }

  static ({String label, Color bg, Color fg, IconData icon}) _statusSpec(String raw) {
    switch (raw) {
      case 'verified':
        return (
          label: 'Vérifié',
          bg: const Color(0xFFDCFCE7),
          fg: const Color(0xFF166534),
          icon: Icons.check_circle_outline,
        );
      case 'batched':
        return (
          label: 'En lot',
          bg: const Color(0xFFE0E7FF),
          fg: const Color(0xFF3730A3),
          icon: Icons.layers_outlined,
        );
      case 'awaiting_manager':
      case 'in_review':
        return (
          label: 'En attente Chef',
          bg: const Color(0xFFDBEAFE),
          fg: const Color(0xFF1E40AF),
          icon: Icons.hourglass_top_rounded,
        );
      case 'approved_for_sage':
        return (
          label: 'Approuvé Sage',
          bg: const Color(0xFFD1FAE5),
          fg: const Color(0xFF065F46),
          icon: Icons.verified_outlined,
        );
      case 'preparing':
      case 'preparing_in_sage':
      case 'processing':
      case 'uploading':
        return (
          label: 'Traitement...',
          bg: const Color(0xFFE0F2FE),
          fg: const Color(0xFF0369A1),
          icon: Icons.sync_rounded,
        );
      case 'prepared':
      case 'prepared_in_sage':
        return (
          label: 'Brouillon Sage prêt',
          bg: const Color(0xFFCCFBF1),
          fg: const Color(0xFF0F766E),
          icon: Icons.description_outlined,
        );
      case 'completed':
      case 'registered_in_sage':
      case 'uploaded':
        return (
          label: raw == 'uploaded' ? 'Envoyé' : 'Enregistré Sage',
          bg: const Color(0xFFDCFCE7),
          fg: const Color(0xFF15803D),
          icon: Icons.task_alt_rounded,
        );
      case 'needs_correction':
      case 'partial_failure':
      case 'pending':
        return (
          label: raw == 'pending'
              ? 'En attente'
              : (raw == 'partial_failure' ? 'Reprise requise' : 'À vérifier'),
          bg: const Color(0xFFFEF3C7),
          fg: const Color(0xFFB45309),
          icon: Icons.warning_amber_rounded,
        );
      case 'rejected':
      case 'failed':
        return (
          label: raw == 'rejected' ? 'Rejeté' : 'Échec',
          bg: const Color(0xFFFEE2E2),
          fg: const Color(0xFFB91C1C),
          icon: Icons.error_outline_rounded,
        );
      case 'open':
        return (
          label: 'Lot ouvert',
          bg: const Color(0xFFE0F2FE),
          fg: const Color(0xFF0369A1),
          icon: Icons.folder_open_rounded,
        );
      case 'draft':
        return (
          label: 'Brouillon',
          bg: const Color(0xFFF1F5F9),
          fg: const Color(0xFF475569),
          icon: Icons.edit_note_rounded,
        );
      default:
        return (
          label: raw,
          bg: const Color(0xFFF1F5F9),
          fg: const Color(0xFF334155),
          icon: Icons.info_outline,
        );
    }
  }
}

/// Translate low-level technical errors into clear French operator messages.
String formatFriendlyError(Object err) {
  final raw = err.toString().replaceFirst('Exception: ', '');
  if (raw.contains('TimeoutException') || raw.contains('timed out')) {
    return 'Délai dépassé : le serveur ou l’OCR met trop de temps. Vérifiez la connexion et réessayez.';
  }
  if (raw.contains('SocketException') ||
      raw.contains('Connection refused') ||
      raw.contains('ClientException') ||
      raw.contains('Failed host lookup')) {
    return 'Serveur StockFlow inaccessible. Vérifiez le câble USB / Wi-Fi ou l’adresse serveur.';
  }
  if (raw.contains('Invalid username or password')) {
    return 'Identifiant ou mot de passe incorrect.';
  }
  if (raw.contains('Too many failed login attempts')) {
    return 'Trop de tentatives échouées. Patientez quelques minutes avant de réessayer.';
  }
  if (raw.contains('Session expirée') || raw.contains('401')) {
    return 'Session expirée : veuillez vous reconnecter.';
  }
  return raw;
}
