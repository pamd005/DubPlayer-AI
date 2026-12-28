import 'package:flutter/material.dart';
import '../models/dub_models.dart';
import '../theme/dub_theme.dart';

class LanguageDetectResultChoice {
  final String targetLanguage;
  final bool voiceCloneConsent;
  const LanguageDetectResultChoice({
    required this.targetLanguage,
    required this.voiceCloneConsent,
  });
}

Future<LanguageDetectResultChoice?> showLanguageDetectDialog(
  BuildContext context, {
  required DetectLanguageResult result,
  required bool initialCloneConsent,
}) {
  return showDialog<LanguageDetectResultChoice>(
    context: context,
    barrierDismissible: true,
    builder: (ctx) => _LanguageDetectDialog(
      result: result,
      initialCloneConsent: initialCloneConsent,
    ),
  );
}

class _LanguageDetectDialog extends StatefulWidget {
  final DetectLanguageResult result;
  final bool initialCloneConsent;

  const _LanguageDetectDialog({
    required this.result,
    required this.initialCloneConsent,
  });

  @override
  State<_LanguageDetectDialog> createState() => _LanguageDetectDialogState();
}

class _LanguageDetectDialogState extends State<_LanguageDetectDialog> {
  late bool _cloneConsent = widget.initialCloneConsent;

  @override
  Widget build(BuildContext context) {
    final pct = (widget.result.confidence * 100).round();
    return Dialog(
      backgroundColor: DubTheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(22),
        side: const BorderSide(color: Color(0x5522D3EE)),
      ),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 460),
        child: Padding(
          padding: const EdgeInsets.all(22),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: DubTheme.cyan.withOpacity(0.14),
                  borderRadius: BorderRadius.circular(999),
                ),
                child: const Text(
                  '🎙 Auto Language Detection',
                  style: TextStyle(
                    color: DubTheme.cyan,
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Text(
                'Detected Language: ${widget.result.languageName}.',
                style: const TextStyle(
                  fontSize: 20,
                  fontWeight: FontWeight.w800,
                  color: DubTheme.textPrimary,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                'Which language would you like to hear? ($pct% confidence)',
                style: const TextStyle(color: DubTheme.textMuted, fontSize: 14),
              ),
              if (widget.result.sampleText.isNotEmpty) ...[
                const SizedBox(height: 10),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: Colors.white.withOpacity(0.04),
                    borderRadius: BorderRadius.circular(10),
                    border: const Border(
                      left: BorderSide(color: DubTheme.indigo, width: 3),
                    ),
                  ),
                  child: Text(
                    '“${widget.result.sampleText}”',
                    style: const TextStyle(
                      fontSize: 12.5,
                      color: DubTheme.textMuted,
                      fontStyle: FontStyle.italic,
                    ),
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
              const SizedBox(height: 14),
              ConstrainedBox(
                constraints: const BoxConstraints(maxHeight: 220),
                child: GridView.builder(
                  shrinkWrap: true,
                  gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                    crossAxisCount: 2,
                    mainAxisSpacing: 8,
                    crossAxisSpacing: 8,
                    childAspectRatio: 2.8,
                  ),
                  itemCount: widget.result.suggestedTargets.length,
                  itemBuilder: (_, idx) {
                    final lang = widget.result.suggestedTargets[idx];
                    return InkWell(
                      borderRadius: BorderRadius.circular(12),
                      onTap: () => Navigator.of(ctxOrContext(context)).pop(
                        LanguageDetectResultChoice(
                          targetLanguage: lang.code,
                          voiceCloneConsent: _cloneConsent,
                        ),
                      ),
                      child: Ink(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 10, vertical: 6),
                        decoration: BoxDecoration(
                          color: DubTheme.surfaceElevated,
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(
                            color: lang.featured
                                ? DubTheme.cyan.withOpacity(0.45)
                                : DubTheme.border,
                          ),
                        ),
                        child: Column(
                          mainAxisAlignment: MainAxisAlignment.center,
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '${lang.flag} ${lang.name}',
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 13,
                              ),
                              overflow: TextOverflow.ellipsis,
                            ),
                            Text(
                              lang.nativeName,
                              style: const TextStyle(
                                fontSize: 11,
                                color: DubTheme.textMuted,
                              ),
                              overflow: TextOverflow.ellipsis,
                            ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
              ),
              const SizedBox(height: 10),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: _cloneConsent,
                activeColor: DubTheme.cyan,
                onChanged: (v) => setState(() => _cloneConsent = v ?? false),
                title: const Text(
                  "Preserve original speaker's voice (with consent)",
                  style: TextStyle(fontSize: 12.5),
                ),
                controlAffinity: ListTileControlAffinity.leading,
              ),
              Align(
                alignment: Alignment.centerRight,
                child: TextButton(
                  onPressed: () => Navigator.of(context).pop(null),
                  child: const Text('Watch Original Audio'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  BuildContext ctxOrContext(BuildContext c) => c;
}
