#pragma once

#include "sha256.h"

#include <chrono>
#include <cstdio>
#include <functional>
#include <utility>

namespace recovery {

// Hashes a known list of files as one job: the callback sees bytes of the whole job.
class HashJob {
public:
    HashJob(const VerifyProgress& progress, uint64_t total) : progress_(progress), total_(total) {}

    // Nothing on a read error or a cancel; Cancelled() tells them apart.
    std::optional<std::string> Hash(const std::filesystem::path& path) {
        if (!progress_) return Sha256File(path);
        return Sha256File(path, [this](uint64_t bytes) {
            done_ += bytes;
            cancelled_ = !progress_(done_, total_);
            return !cancelled_;
        });
    }
    bool Cancelled() const { return cancelled_; }

private:
    const VerifyProgress& progress_;
    uint64_t total_;
    uint64_t done_ = 0;
    bool cancelled_ = false;
};

// Prints a line at the start, then every few seconds and at the end. `stop` (optional) ends the job.
inline VerifyProgress PrintVerifyProgress(const char* what, std::function<bool()> stop = {}) {
    using Clock = std::chrono::steady_clock;
    return [what, stop = std::move(stop), next = Clock::time_point{}](
               uint64_t done, uint64_t total) mutable {
        const auto now = Clock::now();
        if (now >= next || done >= total) {
            constexpr double gb = 1024.0 * 1024.0 * 1024.0;
            printf("%s: %5.1f%%  %.2f/%.2f GB\n", what,
                   total ? 100.0 * static_cast<double>(done) / static_cast<double>(total) : 100.0,
                   static_cast<double>(done) / gb, static_cast<double>(total) / gb);
            fflush(stdout);
            next = now + std::chrono::seconds(10);
        }
        return !(stop && stop());
    };
}

}  // namespace recovery
