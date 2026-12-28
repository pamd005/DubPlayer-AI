package com.dubplayer.ai

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        flutterEngine
            .platformViewsController
            .registry
            .registerViewFactory(
                "com.dubplayer.ai/media3_player",
                Media3VideoPlatformViewFactory(flutterEngine.dartExecutor.binaryMessenger)
            )
    }
}
