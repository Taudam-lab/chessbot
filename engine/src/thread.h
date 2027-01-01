// Thread minimal, partage par l'interface UCI (thread de recherche) et la
// recherche elle-meme (threads auxiliaires du Lazy SMP). Le MinGW de
// developpement (modele de threads win32) ne fournit pas std::thread : on
// passe alors par l'API Windows.
#pragma once

#include <functional>
#include <memory>
#include <utility>

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <thread>
#endif

namespace chess {

class Thread {
public:
    Thread() = default;
    Thread(const Thread&) = delete;
    Thread& operator=(const Thread&) = delete;

    void start(std::function<void()> fn) {
        join();
        fn_ = std::move(fn);
#if defined(_WIN32)
        handle_ = CreateThread(nullptr, 0, &Thread::trampoline, this, 0, nullptr);
#else
        thread_.reset(new std::thread(fn_));
#endif
    }

    void join() {
#if defined(_WIN32)
        if (handle_) {
            WaitForSingleObject(handle_, INFINITE);
            CloseHandle(handle_);
            handle_ = nullptr;
        }
#else
        if (thread_ && thread_->joinable()) thread_->join();
        thread_.reset();
#endif
    }

    ~Thread() { join(); }

private:
    std::function<void()> fn_;
#if defined(_WIN32)
    HANDLE handle_ = nullptr;
    static DWORD WINAPI trampoline(LPVOID self) {
        static_cast<Thread*>(self)->fn_();
        return 0;
    }
#else
    std::unique_ptr<std::thread> thread_;
#endif
};

}  // namespace chess
