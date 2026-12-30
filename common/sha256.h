#pragma once

#include <cstdint>
#include <filesystem>
#include <functional>
#include <optional>
#include <string>

namespace recovery {

// Called while a job hashes files: bytes done and bytes in all. Returning false cancels the job.
using VerifyProgress = std::function<bool(uint64_t done, uint64_t total)>;

// `on_block` (optional) gets the size of every block just hashed; false stops, and the result is empty.
std::optional<std::string> Sha256File(const std::filesystem::path& path,
                                      const std::function<bool(uint64_t)>& on_block = {});

}  // namespace recovery
