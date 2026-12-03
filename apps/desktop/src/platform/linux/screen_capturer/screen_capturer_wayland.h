/*
 * @Author: DI JUNKUN
 * @Date: 2026-03-22
 * Copyright (c) 2026 by DI JUNKUN, All Rights Reserved.
 */

#ifndef _SCREEN_CAPTURER_WAYLAND_H_
#define _SCREEN_CAPTURER_WAYLAND_H_

struct DBusConnection;
struct DBusMessageIter;
struct pw_context;
struct pw_core;
struct pw_buffer;
struct spa_source;
struct pw_stream;
struct pw_thread_loop;

#include <atomic>
#include <chrono>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "screen_capturer.h"

namespace crossdesk {

class LinuxCursorThemeMatcher;

class ScreenCapturerWayland : public ScreenCapturer {
 public:
  enum class PipeWireConnectMode { kTargetObject, kNodeId, kAny };

 public:
  ScreenCapturerWayland();
  ~ScreenCapturerWayland();

 public:
  int Init(const int fps, cb_desktop_data cb) override;
  void SetCaptureFrameRate(int fps) override { if (fps > 0) fps_ = fps; }
  int Destroy() override;
  int Start(bool show_cursor) override;
  int Stop() override;

  int Pause(int monitor_index) override;
  int Resume(int monitor_index) override;

  int SwitchTo(int monitor_index) override;
  int ResetToInitialMonitor() override;

  std::vector<DisplayInfo> GetDisplayInfoList() override;

 private:
  bool CheckPortalAvailability() const;
  bool ConnectSessionBus();
  bool CreatePortalSession();
  bool SelectPortalDevices();
  bool SelectPortalSource();
  bool GetAvailableCursorModes(uint32_t* modes) const;
  bool StartPortalSession();
  bool ParsePortalStreams(DBusMessageIter* streams);
  bool SelectActiveStream(int index);
  bool EnsurePipeWireRuntimeAvailable() const;
  bool OpenPipeWireRemote();
  bool SetupPipeWireStream(bool relaxed_connect, PipeWireConnectMode mode);
  std::string LoadDesktopRestoreData() const;
  void SaveDesktopRestoreData(const std::string& restore_data);
  void ForgetStoredConsent();

  void Run();
  void CleanupPipeWire();
  void CleanupDbus();
  void ClosePortalSession();
  void HandlePipeWireBuffer();
  void DeliverPendingFrame();
  void UpdateDisplayGeometry(int width, int height);

 private:
  static constexpr int kFallbackWidth = 1920;
  static constexpr int kFallbackHeight = 1080;

  // One portal screencast stream per selected monitor. The portal reports the
  // stream size in logical pixels, which is also the absolute pointer space.
  struct PortalStreamInfo {
    uint32_t node_id = 0;
    int width = 0;
    int height = 0;
  };

  std::thread thread_;
  std::atomic<bool> running_{false};
  std::atomic<bool> paused_{false};
  std::atomic<int> monitor_index_{0};
  std::atomic<int> active_stream_index_{0};
  std::atomic<int> pending_switch_{-1};
  mutable std::mutex display_mutex_;
  std::atomic<bool> pipewire_format_ready_{false};
  std::atomic<int64_t> pipewire_stream_start_ms_{0};
  std::atomic<int64_t> pipewire_last_frame_ms_{0};
  int initial_monitor_index_ = 0;
  std::atomic<bool> show_cursor_{true};
  std::atomic<int> fps_{60};
  cb_desktop_data callback_ = nullptr;
  std::vector<DisplayInfo> display_info_list_;
  std::vector<PortalStreamInfo> portal_streams_;
  std::string restore_data_;
  // Cleared when the portal rejects the persisted consent, so the retry never
  // resends options the backend refused.
  bool persist_consent_ = true;

  DBusConnection* dbus_connection_ = nullptr;
  std::string session_handle_;
  std::string display_name_ = "WAYLAND0";
  uint32_t pipewire_node_id_ = 0;
  int pipewire_fd_ = -1;

  pw_thread_loop* pw_thread_loop_ = nullptr;
  pw_context* pw_context_ = nullptr;
  pw_core* pw_core_ = nullptr;
  pw_stream* pw_stream_ = nullptr;
  void* stream_listener_ = nullptr;
  // Owned by the PipeWire loop. Keep the newest image until its deadline,
  // including the final update before a compositor stops producing buffers.
  spa_source* delivery_timer_ = nullptr;
  pw_buffer* pending_frame_ = nullptr;
  std::chrono::steady_clock::time_point next_delivery_{};
  bool pipewire_initialized_ = false;
  bool pipewire_thread_loop_started_ = false;
  bool pointer_granted_ = false;
  bool touch_granted_ = false;
  bool shared_session_registered_ = false;
  bool cursor_metadata_enabled_ = false;
  bool cursor_metadata_seen_ = false;
  uint32_t cursor_metadata_missing_buffers_ = 0;
  uint32_t spa_video_format_ = 0;
  int frame_width_ = 0;
  int frame_height_ = 0;
  int frame_stride_ = 0;
  int logical_width_ = 0;
  int logical_height_ = 0;
  std::unique_ptr<LinuxCursorThemeMatcher> cursor_theme_matcher_;

  std::vector<uint8_t> nv12_;
};

}  // namespace crossdesk

#endif
