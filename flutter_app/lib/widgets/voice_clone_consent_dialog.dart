import 'package:flutter/material.dart';
import '../theme/dub_theme.dart';

Future<bool> showVoiceCloneConsentDialog(BuildContext context) async {
  final res = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      backgroundColor: DubTheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(color: DubTheme.amber.withOpacity(0.45)),
      ),
      title: const Text('🗣️ Enable AI Voice Cloning?'),
      content: const Text(
        'DubPlayer AI analyzes the speaker’s pitch (F0) and spectral timbre in memory to adapt the dubbed voice.\n\n'
        '• Confirm you have permission to adapt voices in this video.\n'
        '• Voice profiles are strictly ephemeral for this session and purged immediately on close or revoke.\n'
        '• Works live for Hindi, Marathi, Tamil, Telugu, and more.',
        style: TextStyle(color: DubTheme.textMuted, fontSize: 13.5, height: 1.45),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(ctx).pop(false),
          child: const Text('Keep Neural Voice'),
        ),
        FilledButton(
          style: FilledButton.styleFrom(
            backgroundColor: DubTheme.cyan,
            foregroundColor: const Color(0xFF06101C),
          ),
          onPressed: () => Navigator.of(ctx).pop(true),
          child: const Text('I Consent — Enable'),
        ),
      ],
    ),
  );
  return res ?? false;
}
