#include "bt_construct/bt_validator.hpp"

#include <algorithm>
#include <cctype>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <system_error>
#include <vector>

namespace fs = std::filesystem;

namespace {

bool isXmlFile(const fs::path& path) {
  std::string extension = path.extension().string();
  std::transform(extension.begin(), extension.end(), extension.begin(),
                 [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
  return extension == ".xml";
}

int processTrees(const fs::path& inputDirectory, const fs::path& outputDirectory) {
  std::error_code error;
  if (!fs::is_directory(inputDirectory, error) || error) {
    std::cerr << "Input directory does not exist or cannot be read: " << inputDirectory << '\n';
    return 1;
  }

  fs::create_directories(outputDirectory, error);
  if (error) {
    std::cerr << "Could not create output directory " << outputDirectory << ": "
              << error.message() << '\n';
    return 1;
  }

  std::vector<fs::path> treeFiles;
  fs::directory_iterator iterator(inputDirectory, error);
  const fs::directory_iterator end;
  if (error) {
    std::cerr << "Could not read input directory " << inputDirectory << ": "
              << error.message() << '\n';
    return 1;
  }
  for (; iterator != end; iterator.increment(error)) {
    if (error) {
      std::cerr << "Error while reading input directory " << inputDirectory << ": "
                << error.message() << '\n';
      return 1;
    }
    if (iterator->is_regular_file(error) && !error && isXmlFile(iterator->path())) {
      treeFiles.push_back(iterator->path());
    }
    if (error) {
      std::cerr << "Could not inspect input file " << iterator->path() << ": "
                << error.message() << '\n';
      return 1;
    }
  }
  if (error) {
    std::cerr << "Error while reading input directory " << inputDirectory << ": "
              << error.message() << '\n';
    return 1;
  }

  std::sort(treeFiles.begin(), treeFiles.end());
  for (const auto& treeFile : treeFiles) {
    const fs::path outputFile = outputDirectory / (treeFile.filename().string() + ".txt");
    const std::string result = bt_construct::validateBehaviorTreeFile(treeFile.string());
    std::ofstream output(outputFile, std::ios::out | std::ios::trunc);
    if (!output) {
      std::cerr << "Could not open output file " << outputFile << '\n';
      return 1;
    }
    output << result << '\n';
    output.close();
    if (!output) {
      std::cerr << "Could not write output file " << outputFile << '\n';
      return 1;
    }
    std::cout << treeFile.filename().string() << " -> " << outputFile.string() << '\n';
  }

  if (treeFiles.empty()) {
    std::cout << "No XML trees found in " << inputDirectory << '\n';
  }
  return 0;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc > 3) {
    std::cerr << "usage: test_bt_validator [input_directory [output_directory]]\n";
    return 2;
  }

  const fs::path testDirectory = fs::path(__FILE__).parent_path();
  const fs::path inputDirectory =
      argc >= 2 ? fs::path(argv[1]) : testDirectory / "input";
  const fs::path outputDirectory =
      argc >= 3 ? fs::path(argv[2]) : testDirectory / "output";

  try {
    return processTrees(inputDirectory, outputDirectory);
  } catch (const fs::filesystem_error& error) {
    std::cerr << "Filesystem error: " << error.what() << '\n';
  }
  return 1;
}
