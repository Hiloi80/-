[app]
title = HostCraft
package.name = hostcraft
package.domain = org.hostcraft
source.dir = .
source.include_exts = py,kv,png,jpg,atlas,json,txt,db
version = 0.1
requirements = python3,kivy
orientation = portrait
fullscreen = 0
android.permissions = INTERNET,ACCESS_NETWORK_STATE,ACCESS_WIFI_STATE,FOREGROUND_SERVICE
android.api = 35
android.minapi = 23
android.archs = arm64-v8a
android.allow_backup = True
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
