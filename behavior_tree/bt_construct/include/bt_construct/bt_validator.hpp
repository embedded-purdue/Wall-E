#pragma once

#include <algorithm>
#include <cctype>
#include <fstream>
#include <iterator>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

namespace bt_construct {
namespace bt_validator_detail {

struct Element {
  std::string name;
  std::string snippet;
  std::map<std::string, std::string> attributes;
  std::vector<std::unique_ptr<Element>> children;
  int line = 1;
};

struct TraceFrame {
  std::string tree;
  int line;
  std::string snippet;
};

struct Diagnostic {
  std::string exception;
  std::string message;
  std::vector<TraceFrame> frames;
};

struct SkillAttributeSpec {
  std::set<std::string> required;
  std::set<std::string> optional;
};

inline const std::set<std::string>& controlNodes();
inline const std::set<std::string>& decoratorNodes();
inline const std::set<std::string>& conditionNodes();
inline const std::set<std::string>& actionNodes();
inline const std::set<std::string>& builtinLeaves();
inline const std::set<std::string>& deprecatedSkillNames();
inline bool isKnownNodeName(const std::string& name);
inline std::string controlSuggestion(const std::string& name);
inline std::string skillSuggestion(const std::string& name);
inline std::string skillAttributeError(const Element& element);

class XmlParser {
 public:
  explicit XmlParser(const std::string& source) : source_(source) {}

  std::unique_ptr<Element> parse() {
    std::unique_ptr<Element> document;
    std::vector<Element*> open;

    if (source_.compare(0, 3, "\xef\xbb\xbf") == 0) position_ = 3;
    while (position_ < source_.size()) {
      if (source_[position_] != '<') {
        parseText(open);
        continue;
      }

      if (startsWith("<!--")) {
        skipComment();
      } else if (startsWith("<?")) {
        skipUntil("?>", "unterminated XML declaration");
      } else if (startsWith("<![CDATA[")) {
        if (open.empty()) fail("CDATA is only allowed inside the document element");
        skipUntil("]]>", "unterminated CDATA section");
      } else if (startsWith("<!DOCTYPE")) {
        skipDoctype();
      } else if (startsWith("</")) {
        parseClosingTag(open);
      } else if (startsWith("<!")) {
        fail("unsupported XML declaration");
      } else {
        parseOpeningTag(document, open);
      }
    }

    if (!open.empty()) {
      fail("unclosed element <" + open.back()->name + ">");
    }
    if (!document) {
      fail("XML document has no root element");
    }
    return document;
  }

  int errorLine() const { return errorLine_ == 0 ? line_ : errorLine_; }
  const std::string& errorTree() const {
    static const std::string empty;
    return activeTreeIds_.empty() ? empty : activeTreeIds_.back();
  }

 private:
  bool startsWith(const std::string& value) const {
    return source_.compare(position_, value.size(), value) == 0;
  }

  void advance() {
    const char current = source_[position_++];
    if (current == '\n' || (current == '\r' &&
                             (position_ == source_.size() || source_[position_] != '\n'))) {
      ++line_;
    }
  }

  void parseText(const std::vector<Element*>& open) {
    const size_t start = position_;
    while (position_ < source_.size() && source_[position_] != '<') advance();
    const std::string text = source_.substr(start, position_ - start);
    if (open.empty() &&
        std::any_of(text.begin(), text.end(),
                    [](char c) { return !std::isspace(static_cast<unsigned char>(c)); })) {
      fail("text is not allowed outside the document element");
    }
    validateEntityReferences(text);
  }

  void skipComment() {
    const size_t contentStart = position_ + 4;
    const size_t end = source_.find("-->", contentStart);
    if (end == std::string::npos) fail("unterminated XML comment");
    if (source_.find("--", contentStart) < end) fail("'--' is not allowed inside an XML comment");
    while (position_ < end + 3) advance();
  }

  void validateEntityReferences(const std::string& value) const {
    for (size_t position = 0; position < value.size();) {
      const size_t ampersand = value.find('&', position);
      if (ampersand == std::string::npos) return;
      const size_t semicolon = value.find(';', ampersand + 1);
      if (semicolon == std::string::npos) fail("unterminated XML entity reference");
      const std::string entity = value.substr(ampersand + 1, semicolon - ampersand - 1);
      if (entity.empty()) fail("empty XML entity reference");
      if (entity[0] == '#') {
        size_t digit = 1;
        int base = 10;
        if (digit < entity.size() && (entity[digit] == 'x' || entity[digit] == 'X')) {
          ++digit;
          base = 16;
        }
        if (digit == entity.size()) fail("invalid numeric XML entity reference");
        for (; digit < entity.size(); ++digit) {
          const unsigned char c = static_cast<unsigned char>(entity[digit]);
          const bool validDigit = base == 16 ? std::isxdigit(c) != 0 : std::isdigit(c) != 0;
          if (!validDigit) fail("invalid numeric XML entity reference");
        }
      } else if (!isNameStart(entity[0]) ||
                 !std::all_of(entity.begin() + 1, entity.end(), isNameChar)) {
        fail("invalid XML entity reference");
      }
      position = semicolon + 1;
    }
  }

  void skipUntil(const std::string& terminator, const std::string& error) {
    while (position_ < source_.size() && !startsWith(terminator)) advance();
    if (position_ == source_.size()) fail(error);
    for (size_t i = 0; i < terminator.size(); ++i) advance();
  }

  void skipDoctype() {
    int bracketDepth = 0;
    char quote = '\0';
    while (position_ < source_.size()) {
      const char current = source_[position_];
      if (quote != '\0') {
        if (current == quote) quote = '\0';
      } else if (current == '"' || current == '\'') {
        quote = current;
      } else if (current == '[') {
        ++bracketDepth;
      } else if (current == ']') {
        --bracketDepth;
      } else if (current == '>' && bracketDepth == 0) {
        advance();
        return;
      }
      advance();
    }
    fail("unterminated DOCTYPE declaration");
  }

  static bool isNameStart(char c) {
    const unsigned char value = static_cast<unsigned char>(c);
    return std::isalpha(value) || c == '_' || c == ':';
  }

  static bool isNameChar(char c) {
    const unsigned char value = static_cast<unsigned char>(c);
    return isNameStart(c) || std::isdigit(value) || c == '-' || c == '.';
  }

  std::string parseName() {
    if (position_ >= source_.size() || !isNameStart(source_[position_])) {
      fail("expected an XML name");
    }
    const size_t start = position_;
    while (position_ < source_.size() && isNameChar(source_[position_])) advance();
    return source_.substr(start, position_ - start);
  }

  void skipWhitespace() {
    while (position_ < source_.size() &&
           std::isspace(static_cast<unsigned char>(source_[position_]))) {
      advance();
    }
  }

  std::string parseAttributeValue() {
    if (position_ >= source_.size() ||
        (source_[position_] != '"' && source_[position_] != '\'')) {
      fail("attribute values must be quoted");
    }
    const char quote = source_[position_];
    advance();
    const size_t start = position_;
    while (position_ < source_.size() && source_[position_] != quote) {
      if (source_[position_] == '<') fail("'<' is not allowed in an attribute value");
      advance();
    }
    if (position_ == source_.size()) fail("unterminated attribute value");
    const std::string value = source_.substr(start, position_ - start);
    advance();
    validateEntityReferences(value);
    return value;
  }

  void parseOpeningTag(std::unique_ptr<Element>& document, std::vector<Element*>& open) {
    const int elementLine = line_;
    const size_t start = position_;
    advance();

    auto element = std::make_unique<Element>();
    element->line = elementLine;
    element->name = parseName();
    const bool insideBehaviorTree =
        std::any_of(open.begin(), open.end(),
                    [](const Element* ancestor) { return ancestor->name == "BehaviorTree"; });
    if (insideBehaviorTree && !isKnownNodeName(element->name)) {
      const std::string suggestion = controlSuggestion(element->name);
      if (!suggestion.empty()) {
        failAt(elementLine, "invalid control node \"" + element->name +
                                "\"; did you mean \"" + suggestion + "\"?");
      }
      const std::string skill = skillSuggestion(element->name);
      std::string message = "unknown skill \"" + element->name + "\"";
      if (!skill.empty()) message += "; did you mean \"" + skill + "\"?";
      failAt(elementLine, message, "SkillError");
    }

    bool selfClosing = false;
    for (;;) {
      skipWhitespace();
      if (position_ == source_.size()) fail("unterminated opening tag");
      if (source_[position_] == '>') {
        advance();
        break;
      }
      if (source_[position_] == '/') {
        advance();
        if (position_ == source_.size() || source_[position_] != '>') {
          fail("expected '>' after '/'");
        }
        advance();
        selfClosing = true;
        break;
      }

      const std::string name = parseName();
      skipWhitespace();
      if (position_ == source_.size() || source_[position_] != '=') {
        fail("expected '=' after attribute " + name);
      }
      advance();
      skipWhitespace();
      const std::string value = parseAttributeValue();
      if (!element->attributes.emplace(name, value).second) {
        failAt(elementLine, "duplicate attribute \"" + name + "\"", "SkillError");
      }
    }
    if (insideBehaviorTree) {
      const std::string attributeError = skillAttributeError(*element);
      if (!attributeError.empty()) failAt(elementLine, attributeError, "SkillError");
    }
    element->snippet = source_.substr(start, position_ - start);

    Element* inserted = element.get();
    if (open.empty()) {
      if (document) fail("XML document has more than one root element");
      document = std::move(element);
    } else {
      open.back()->children.push_back(std::move(element));
    }
    if (!selfClosing) {
      open.push_back(inserted);
      if (inserted->name == "BehaviorTree") {
        const auto id = inserted->attributes.find("ID");
        activeTreeIds_.push_back(id == inserted->attributes.end() ? "" : id->second);
      }
    }
  }

  void parseClosingTag(std::vector<Element*>& open) {
    advance();
    advance();
    const std::string name = parseName();
    skipWhitespace();
    if (position_ == source_.size() || source_[position_] != '>') {
      fail("expected '>' after closing tag");
    }
    advance();
    if (open.empty()) fail("unexpected closing tag </" + name + ">");
    if (open.back()->name != name) {
      const Element& mismatched = *open.back();
      const std::string suggestion =
          controlNodes().count(mismatched.name) ? "" : controlSuggestion(mismatched.name);
      if (!suggestion.empty()) {
        failAt(mismatched.line, "invalid control node \"" + mismatched.name +
                                    "\"; did you mean \"" + suggestion + "\"?");
      }
      fail("closing tag </" + name + "> does not match <" + mismatched.name + ">");
    }
    open.pop_back();
    if (name == "BehaviorTree") activeTreeIds_.pop_back();
  }

  [[noreturn]] void failAt(int line, const std::string& message,
                           const std::string& exception = "SyntaxError") {
    errorLine_ = line;
    throw Diagnostic{exception, message, {}};
  }

  [[noreturn]] void fail(const std::string& message) const {
    throw Diagnostic{"SyntaxError", message, {}};
  }

  const std::string& source_;
  size_t position_ = 0;
  int line_ = 1;
  int errorLine_ = 0;
  std::vector<std::string> activeTreeIds_;
};

inline const std::set<std::string>& controlNodes() {
  static const std::set<std::string> values = {
      "Sequence",          "SequenceWithMemory", "ReactiveSequence", "Fallback",
      "ReactiveFallback",  "Parallel",           "ParallelAll",      "ParallelAny",
      "IfThenElse",        "WhileDoElse"};
  return values;
}

inline const std::set<std::string>& decoratorNodes() {
  static const std::set<std::string> values = {
      "Inverter", "ForceSuccess", "ForceFailure", "Repeat", "RetryUntilSuccessful",
      "KeepRunningUntilFailure", "Delay", "Timeout", "RunOnce"};
  return values;
}

inline const std::set<std::string>& conditionNodes() {
  static const std::set<std::string> values = {"IsVisible", "IsAt"};
  return values;
}

inline const std::set<std::string>& actionNodes() {
  static const std::set<std::string> values = {
      "SearchFor", "NavigateTo", "Express", "LookAt", "MoveArm",
      "Grab",      "Release",    "Crush"};
  return values;
}

inline const std::set<std::string>& deprecatedSkillNames() {
  static const std::set<std::string> values = {"Say"};
  return values;
}

inline const std::set<std::string>& builtinLeaves() {
  static const std::set<std::string> values = {
      "Script", "SetBlackboard", "UnsetBlackboard", "AlwaysSuccess", "AlwaysFailure"};
  return values;
}

inline bool isKnownNodeName(const std::string& name) {
  return controlNodes().count(name) || decoratorNodes().count(name) ||
         conditionNodes().count(name) || actionNodes().count(name) ||
         builtinLeaves().count(name) || deprecatedSkillNames().count(name) ||
         name == "SubTree";
}

inline int editDistance(const std::string& left, const std::string& right) {
  std::vector<int> previous(right.size() + 1);
  std::vector<int> current(right.size() + 1);
  for (size_t j = 0; j <= right.size(); ++j) previous[j] = static_cast<int>(j);
  for (size_t i = 1; i <= left.size(); ++i) {
    current[0] = static_cast<int>(i);
    for (size_t j = 1; j <= right.size(); ++j) {
      current[j] = std::min({previous[j] + 1, current[j - 1] + 1,
                             previous[j - 1] + (left[i - 1] == right[j - 1] ? 0 : 1)});
    }
    previous.swap(current);
  }
  return previous.back();
}

inline std::string controlSuggestion(const std::string& name) {
  std::string suggestion;
  int best = 3;
  for (const auto& candidate : controlNodes()) {
    const int distance = editDistance(name, candidate);
    if (distance < best) {
      best = distance;
      suggestion = candidate;
    }
  }
  return suggestion;
}

inline std::string skillSuggestion(const std::string& name) {
  std::string suggestion;
  int best = 3;
  const auto consider = [&](const std::set<std::string>& candidates) {
    for (const auto& candidate : candidates) {
      const int distance = editDistance(name, candidate);
      if (distance < best) {
        best = distance;
        suggestion = candidate;
      }
    }
  };
  consider(actionNodes());
  consider(conditionNodes());
  return suggestion;
}

inline const std::map<std::string, SkillAttributeSpec>& skillAttributeSpecs() {
  static const std::map<std::string, SkillAttributeSpec> values = {
      {"SearchFor", {{"object"}, {"hint"}}},
      {"NavigateTo", {{"target"}, {}}},
      {"Express", {{"emotion"}, {}}},
      {"LookAt", {{"target"}, {}}},
      {"IsVisible", {{"object"}, {}}},
      {"IsAt", {{"target"}, {}}},
      {"Grab", {{"object"}, {}}},
      {"MoveArm", {{"pose"}, {}}},
      {"Release", {{}, {"target"}}},
      {"Crush", {{"object"}, {}}}};
  return values;
}

inline std::string attributeSuggestion(const std::string& name,
                                       const std::set<std::string>& candidates) {
  std::string suggestion;
  int best = 3;
  for (const auto& candidate : candidates) {
    const int distance = editDistance(name, candidate);
    if (distance < best) {
      best = distance;
      suggestion = candidate;
    }
  }
  return suggestion;
}

inline std::string skillAttributeError(const Element& element) {
  if (deprecatedSkillNames().count(element.name)) {
    return "skill \"" + element.name + "\" is deprecated and not supported";
  }

  const auto spec = skillAttributeSpecs().find(element.name);
  if (spec == skillAttributeSpecs().end()) return {};

  std::set<std::string> allowed = spec->second.required;
  allowed.insert(spec->second.optional.begin(), spec->second.optional.end());
  for (const auto& attribute : element.attributes) {
    if (!allowed.count(attribute.first)) {
      std::string message =
          "unknown attribute \"" + attribute.first + "\" for skill \"" + element.name + "\"";
      const std::string suggestion = attributeSuggestion(attribute.first, allowed);
      if (!suggestion.empty()) message += "; did you mean \"" + suggestion + "\"?";
      return message;
    }
  }
  for (const auto& attribute : spec->second.required) {
    const auto value = element.attributes.find(attribute);
    if (value == element.attributes.end() || value->second.empty()) {
      return "missing required attribute \"" + attribute + "\" for skill \"" + element.name +
             "\"";
    }
  }
  return {};
}

inline std::string nodeSnippet(const Element& element) {
  if (!element.snippet.empty()) return element.snippet;
  return "<" + element.name + ">";
}

inline void raise(const std::string& exception, const std::string& message,
                  const std::string& tree, const Element& element,
                  const std::vector<TraceFrame>& callers) {
  auto frames = callers;
  frames.push_back({tree, element.line, nodeSnippet(element)});
  throw Diagnostic{exception, message, std::move(frames)};
}

inline void checkNodeNames(const Element& element, const std::string& tree,
                           const std::vector<TraceFrame>& callers) {
  const auto& name = element.name;
  const std::string attributeError = skillAttributeError(element);
  if (!attributeError.empty()) {
    raise("SkillError", attributeError, tree, element, callers);
  }
  if (!isKnownNodeName(name)) {
    const std::string suggestion = controlSuggestion(name);
    if (!suggestion.empty()) {
      raise("SyntaxError",
            "invalid control node \"" + name + "\"; did you mean \"" + suggestion + "\"?",
            tree, element, callers);
    }
    const std::string skill = skillSuggestion(name);
    std::string message = "unknown skill \"" + name + "\"";
    if (!skill.empty()) message += "; did you mean \"" + skill + "\"?";
    raise("SkillError", message, tree, element, callers);
  }
}

inline const Element* findTreeRoot(const Element& definition) {
  if (definition.children.size() != 1) return nullptr;
  return definition.children.front().get();
}

class Validator {
 public:
  Validator(const Element& root, std::map<std::string, const Element*> definitions)
      : root_(root), definitions_(std::move(definitions)) {}

  void run() {
    const auto main = root_.attributes.find("main_tree_to_execute");
    if (main != root_.attributes.end() && definitions_.count(main->second)) {
      validateDefinition(main->second, {}, {});
      return;
    }
    if (definitions_.size() == 1) {
      validateDefinition(definitions_.begin()->first, {}, {});
      return;
    }
    const Element& location = root_;
    raise("NameError", "main_tree_to_execute does not name a BehaviorTree in this file",
          "<root>", location, {});
  }

 private:
  void validateDefinition(const std::string& id, const std::vector<TraceFrame>& callers,
                          std::set<std::string> active) {
    const auto found = definitions_.find(id);
    if (found == definitions_.end()) {
      throw Diagnostic{"NameError", "unknown subtree \"" + id + "\"", callers};
    }
    if (!active.insert(id).second) {
      const Element& definition = *found->second;
      raise("ValueError", "recursive SubTree reference to \"" + id + "\"", id,
            definition, callers);
    }

    const Element* treeRoot = findTreeRoot(*found->second);
    if (treeRoot == nullptr) {
      raise("SyntaxError", "a BehaviorTree must contain exactly one root node", id,
            *found->second, callers);
    }
    checkNodes(*treeRoot, id, callers);
    validateBackchainRoot(*treeRoot, id, callers, active);
  }

  void checkNodes(const Element& element, const std::string& tree,
                  const std::vector<TraceFrame>& callers) {
    checkNodeNames(element, tree, callers);

    const bool leaf = conditionNodes().count(element.name) || actionNodes().count(element.name) ||
                      builtinLeaves().count(element.name);
    if (leaf && !element.children.empty()) {
      raise("SyntaxError", "leaf node \"" + element.name + "\" cannot contain child nodes",
            tree, element, callers);
    }
    if (decoratorNodes().count(element.name) && element.children.size() != 1) {
      raise("SyntaxError", "decorator \"" + element.name + "\" requires exactly one child",
            tree, element, callers);
    }
    if (controlNodes().count(element.name) && element.children.empty()) {
      raise("SyntaxError", "control node \"" + element.name + "\" requires child nodes",
            tree, element, callers);
    }
    if (element.name == "IfThenElse" &&
        (element.children.size() < 2 || element.children.size() > 3)) {
      raise("SyntaxError", "IfThenElse requires two or three child nodes", tree, element,
            callers);
    }
    for (const auto& child : element.children) {
      checkNodes(*child, tree, callers);
    }
  }

  void validateBackchainRoot(const Element& element, const std::string& tree,
                             const std::vector<TraceFrame>& callers,
                             const std::set<std::string>& active) {
    if (actionNodes().count(element.name) || builtinLeaves().count(element.name)) {
      return;
    }
    if (element.name == "Fallback") {
      validateFallback(element, tree, callers, active);
      return;
    }
    if (element.name != "Sequence" || element.children.empty()) {
      raise("ValueError",
            "a tree must start with an action leaf, a Fallback goal, or a Sequence of "
            "action leaves and Fallback goals",
            tree, element, callers);
    }
    for (const auto& child : element.children) {
      if (actionNodes().count(child->name) || builtinLeaves().count(child->name)) {
        continue;
      }
      if (child->name != "Fallback") {
        raise("ValueError",
              "top-level Sequence children must be action leaves or Fallback goals; found <" +
                  child->name + ">",
              tree, *child, callers);
      }
      validateFallback(*child, tree, callers, active);
    }
  }

  void validateFallback(const Element& element, const std::string& tree,
                        const std::vector<TraceFrame>& callers,
                        const std::set<std::string>& active) {
    if (element.children.size() != 2) {
      raise("ValueError", "a backchaining Fallback requires a postcondition and an action plan",
            tree, element, callers);
    }
    const Element& postcondition = *element.children[0];
    if (!conditionNodes().count(postcondition.name)) {
      raise("ValueError",
            "the first Fallback child must be a postcondition condition; found <" +
                postcondition.name + ">",
            tree, postcondition, callers);
    }
    validatePlan(*element.children[1], tree, callers, active);
  }

  void validatePlan(const Element& element, const std::string& tree,
                    const std::vector<TraceFrame>& callers,
                    const std::set<std::string>& active) {
    if (actionNodes().count(element.name) || builtinLeaves().count(element.name)) {
      return;
    }
    if (element.name == "SubTree") {
      const auto id = element.attributes.find("ID");
      if (id == element.attributes.end() || id->second.empty()) {
        raise("SyntaxError", "SubTree requires a non-empty ID attribute", tree, element,
              callers);
      }
      const auto definition = definitions_.find(id->second);
      if (definition == definitions_.end()) {
        raise("NameError", "unknown subtree \"" + id->second + "\"", tree, element,
              callers);
      }
      if (active.count(id->second)) {
        raise("ValueError", "recursive SubTree reference to \"" + id->second + "\"",
              tree, element, callers);
      }
      auto nestedCallers = callers;
      nestedCallers.push_back({tree, element.line, nodeSnippet(element)});
      validateDefinition(id->second, nestedCallers, active);
      return;
    }
    if (element.name == "Fallback") {
      validateFallback(element, tree, callers, active);
      return;
    }
    if (element.name == "Sequence") {
      if (element.children.empty()) {
        raise("SyntaxError", "an action plan Sequence cannot be empty", tree, element,
              callers);
      }
      for (const auto& child : element.children) {
        if (conditionNodes().count(child->name)) {
          raise("ValueError",
                "conditions must be used as the first child of a Fallback goal, not directly "
                "inside an action Sequence",
                tree, *child, callers);
        }
        validatePlan(*child, tree, callers, active);
      }
      return;
    }
    raise("ValueError", "expected an action, SubTree, or Sequence action plan; found <" +
                            element.name + ">",
          tree, element, callers);
  }

  const Element& root_;
  std::map<std::string, const Element*> definitions_;
};

inline std::string formatDiagnostic(const Diagnostic& diagnostic) {
  std::ostringstream result;
  result << "Traceback (most nested subtree last):\n";
  for (const auto& frame : diagnostic.frames) {
    result << "    Subtree \"" << frame.tree << "\", line " << frame.line << ":\n"
           << "        " << frame.snippet << '\n';
  }
  result << diagnostic.exception << ": " << diagnostic.message;
  return result.str();
}

inline std::string sourceLine(const std::string& source, int line) {
  std::istringstream input(source);
  std::string current;
  for (int currentLine = 1; currentLine <= line && std::getline(input, current); ++currentLine) {
    if (currentLine == line) {
      const auto first = current.find_first_not_of(" \t\r");
      if (first == std::string::npos) return {};
      const auto last = current.find_last_not_of(" \t\r");
      return current.substr(first, last - first + 1);
    }
  }
  return {};
}

inline std::string formatXmlError(const std::string& message, int line,
                                  const std::string& source,
                                  const std::string& tree = "",
                                  const std::string& exception = "SyntaxError") {
  std::ostringstream result;
  result << "Traceback (most nested subtree last):\n";
  if (tree.empty()) {
    result << "    XML document, line " << line << ":\n";
  } else {
    result << "    Subtree \"" << tree << "\", line " << line << ":\n";
  }
  const std::string snippet = sourceLine(source, line);
  if (!snippet.empty()) result << "        " << snippet << '\n';
  result << exception << ": " << message;
  return result.str();
}

}  // namespace bt_validator_detail

// Returns "valid" or a Python-style diagnostic string. A tree is a single
// action leaf, a Fallback goal, or a Sequence of action leaves and Fallback
// goals. Each Fallback checks a condition before its action or action
// Sequence; nested goals may be Fallbacks inside that Sequence.
inline std::string validateBehaviorTreeFile(const std::string& filePath) {
  std::ifstream input(filePath);
  if (!input) {
    return "Traceback (most nested subtree last):\n"
           "OSError: could not open behavior tree file \"" +
           filePath + "\"";
  }
  const std::string source((std::istreambuf_iterator<char>(input)),
                           std::istreambuf_iterator<char>());
  if (input.bad()) {
    return "Traceback (most nested subtree last):\n"
           "IOError: failed while reading behavior tree file \"" +
           filePath + "\"";
  }

  using namespace bt_validator_detail;
  std::unique_ptr<Element> document;
  XmlParser parser(source);
  try {
    document = parser.parse();
  } catch (const Diagnostic& diagnostic) {
    return formatXmlError(diagnostic.message, parser.errorLine(), source, parser.errorTree(),
                          diagnostic.exception);
  }

  if (document->name != "root") {
    return formatXmlError("expected <root> as the document element", document->line, source);
  }
  const auto format = document->attributes.find("BTCPP_format");
  if (format == document->attributes.end() || format->second != "4") {
    return formatXmlError("expected root attribute BTCPP_format=\"4\"", document->line,
                          source);
  }

  std::map<std::string, const Element*> definitions;
  for (const auto& child : document->children) {
    if (child->name != "BehaviorTree") {
      return formatXmlError("only BehaviorTree elements may appear inside <root>",
                            child->line, source);
    }
    const auto id = child->attributes.find("ID");
    if (id == child->attributes.end() || id->second.empty()) {
      return formatXmlError("BehaviorTree requires a non-empty ID attribute", child->line,
                            source);
    }
    if (!definitions.emplace(id->second, child.get()).second) {
      return formatXmlError("duplicate BehaviorTree ID \"" + id->second + "\"",
                            child->line, source, id->second);
    }
  }
  if (definitions.empty()) {
    return formatXmlError("<root> must contain a BehaviorTree", document->line, source);
  }

  try {
    Validator(*document, std::move(definitions)).run();
    return "valid";
  } catch (const Diagnostic& diagnostic) {
    return formatDiagnostic(diagnostic);
  }
}

}  // namespace bt_construct