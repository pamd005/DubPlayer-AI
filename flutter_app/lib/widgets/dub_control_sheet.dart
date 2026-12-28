import 'package:flutter/material.dart';
import '../models/dub_models.dart';
import '../theme/dub_theme.dart';

class DubControlSheet extends StatelessWidget {
  final String audioMode;
  final String sourceLang;
  final String targetLang;
  final List<LanguageOption> languages;
  final bool voiceCloneConsent;
  final bool preserveBgm;
  final double bgmGain;
  final double duckAmount;
  final PipelineTelemetry? lastTelemetry;
  final ValueChanged<String> onAudioModeChanged;
  final ValueChanged<String> onTargetLangChanged;
  final ValueChanged<bool> onCloneToggled;
  final ValueChanged<bool> onPreserveBgmChanged;
  final ValueChanged<double> onBgmGainChanged;
  final ValueChanged<double> onDuckAmountChanged;

  const DubControlSheet({
    super.key,
    required this.audioMode,
    required this.sourceLang,
    required this.targetLang,
    required this.languages,
    required this.voiceCloneConsent,
    required this.preserveBgm,
    required this.bgmGain,
    required this.duckAmount,
    required this.lastTelemetry,
    required this.onAudioModeChanged,
    required this.onTargetLangChanged,
    required this.onCloneToggled,
    required this.onPreserveBgmChanged,
    required this.onBgmGainChanged,
    required this.onDuckAmountChanged,
  });

  @override
  Widget build(BuildContext context) {
    final t = lastTelemetry;
    return Container(
      padding: const EdgeInsets.fromLTRB(20, 14, 20, 24),
      decoration: const BoxDecoration(
        color: DubTheme.surface,
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Center(
              child: Container(
                width: 40,
                height: 4,
                margin: const EdgeInsets.only(bottom: 14),
                decoration: BoxDecoration(
                  color: Colors.white24,
                  borderRadius: BorderRadius.circular(99),
                ),
              ),
            ),
            const Text(
              'Live AI Dubbing Controls',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 12),
            SegmentedButton<String>(
              segments: const [
                ButtonSegment(
                  value: 'original',
                  label: Text('Original Audio'),
                  icon: Icon(Icons.volume_up_rounded),
                ),
                ButtonSegment(
                  value: 'dubbed',
                  label: Text('AI Dubbed'),
                  icon: Icon(Icons.auto_awesome_rounded),
                ),
              ],
              selected: {audioMode},
              onSelectionChanged: (s) => onAudioModeChanged(s.first),
            ),
            const SizedBox(height: 14),
            DropdownButtonFormField<String>(
              value: languages.any((l) => l.code == targetLang)
                  ? targetLang
                  : null,
              decoration: InputDecoration(
                labelText: 'Target Dub Language (from ${sourceLang.toUpperCase()})',
                filled: true,
                fillColor: DubTheme.surfaceElevated,
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: DubTheme.border),
                ),
              ),
              items: languages
                  .map(
                    (l) => DropdownMenuItem(
                      value: l.code,
                      child: Text('${l.flag} ${l.name} (${l.nativeName})'),
                    ),
                  )
                  .toList(),
              onChanged: (v) {
                if (v != null) onTargetLangChanged(v);
              },
            ),
            const SizedBox(height: 8),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Voice Cloning (with consent)'),
              subtitle: Text(
                voiceCloneConsent
                    ? 'Matching speaker pitch & spectral timbre'
                    : 'Using gender-matched neural voices',
                style: const TextStyle(fontSize: 12, color: DubTheme.textMuted),
              ),
              value: voiceCloneConsent,
              activeColor: DubTheme.emerald,
              onChanged: onCloneToggled,
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Preserve Background Music & SFX'),
              value: preserveBgm,
              activeColor: DubTheme.cyan,
              onChanged: onPreserveBgmChanged,
            ),
            if (preserveBgm) ...[
              Text('BGM Level: ${(bgmGain * 100).round()}%',
                  style: const TextStyle(fontSize: 12, color: DubTheme.textMuted)),
              Slider(
                value: bgmGain.clamp(0.0, 1.3),
                min: 0.0,
                max: 1.3,
                activeColor: DubTheme.cyan,
                onChanged: onBgmGainChanged,
              ),
              Text('Speech Ducking: ${(duckAmount * 100).round()}%',
                  style: const TextStyle(fontSize: 12, color: DubTheme.textMuted)),
              Slider(
                value: duckAmount.clamp(0.0, 0.95),
                min: 0.0,
                max: 0.95,
                activeColor: DubTheme.indigo,
                onChanged: onDuckAmountChanged,
              ),
            ],
            if (t != null) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  _MetricChip('Total', '${t.totalMs.round()}ms'),
                  _MetricChip('Sep', '${t.separateMs.round()}ms'),
                  _MetricChip('ASR', '${t.asrMs.round()}ms'),
                  _MetricChip('Trans', '${t.translateMs.round()}ms'),
                  _MetricChip('TTS', '${t.ttsMs.round()}ms'),
                  _MetricChip('Clone', '${t.cloneMs.round()}ms'),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _MetricChip extends StatelessWidget {
  final String label;
  final String value;
  const _MetricChip(this.label, this.value);

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: DubTheme.surfaceElevated,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: DubTheme.border),
      ),
      child: Text(
        '$label: $value',
        style: const TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w600,
          color: DubTheme.cyan,
        ),
      ),
    );
  }
}
