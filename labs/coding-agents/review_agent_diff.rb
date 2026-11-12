# Reviews a coding agent's patch against AGENTS.md rules that tests cannot
# fully see. Usage: ruby labs/coding-agents/review_agent_diff.rb PATCH_FILE
require 'json'

patch = File.read(ARGV.fetch(0))
listed = JSON.parse(File.read('config/models.json')).fetch('pinned_snapshots').keys
files = patch.scan(%r{^\+\+\+ b/(\S+)}).flatten
removed = patch.lines.select { |line| line.start_with?('-') && !line.start_with?('---') }
added = patch.lines.select { |line| line.start_with?('+') && !line.start_with?('+++') }
findings = []

files.grep(%r{(?:\A|/)\.env|master\.key|credentials}).each { |file| findings << "touches a secrets file: #{file}" }
if files.include?('app/services/prompt_registry.rb') &&
   removed.any? { |line| line.match?(/\b(?:template|model_id|temperature|max_tokens):/) }
  findings << 'edits a published prompt version in place; publish a new chat:vN instead (skill publish-prompt-version)'
end
added.join.scan(/'([a-z0-9.-]+-\d{4}-\d{2}-\d{2})'/).flatten.uniq.each do |model|
  findings << "pins #{model}, which config/models.json does not list" unless listed.include?(model)
end
findings << 'changes code without changing a test' if files.none? { |file| file.match?(%r{\Atest/|/tests/}) }
findings << 'adds text that looks like a secret' if added.join.match?(/sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|PRIVATE KEY-----/)

puts "Files changed: #{files.join(', ')}"
findings.each { |finding| puts "- #{finding}" }
puts(findings.empty? ? 'VERDICT: approve once the suites pass' : "VERDICT: request changes (#{findings.size} findings)")
exit(findings.empty? ? 0 : 1)
