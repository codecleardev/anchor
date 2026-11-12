require 'test_helper'
require 'yaml'

# Checks the files coding agents read: AGENTS.md and every skill under
# .agents/skills. It checks structure and facts, not whether the advice is wise.
class AgentInstructionsTest < ActiveSupport::TestCase
  ROOT = Rails.root
  AGENTS = ROOT.join('AGENTS.md')
  SKILLS = ROOT.join('.agents/skills')
  SECTIONS = ['## Commands', '## Where things live', '## Rules', '## Safety', '## Definition of done'].freeze
  STANDARD_FIELDS = %w[name description license compatibility metadata allowed-tools].freeze
  SKILL_NAME = /\A[a-z0-9]+(?:-[a-z0-9]+)*\z/
  REPO_PATH = %r{`([\w.-]+(?:/[\w.-]+)+/?)`}
  SECRET = /sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:API_KEY|TOKEN|SECRET)\s*=\s*\S{8,}/

  test 'AGENTS.md has the sections agents need and stays short' do
    assert AGENTS.file?, 'AGENTS.md is missing from the repository root'
    lines = AGENTS.read.lines.map(&:strip)
    SECTIONS.each { |heading| assert_includes lines, heading, "AGENTS.md lacks #{heading}" }
    assert AGENTS.size < 32 * 1024, 'AGENTS.md is over 32 KiB, the default size Codex reads'
    assert lines.size <= 150, "AGENTS.md has #{lines.size} lines; move procedures into skills"
  end

  test 'every repository path named in agent files exists' do
    assert AGENTS.file?, 'AGENTS.md is missing from the repository root'
    agent_files.each do |file|
      file.read.scan(REPO_PATH).flatten.uniq.each do |path|
        assert ROOT.join(path).exist?, "#{file.relative_path_from(ROOT)} names #{path}, which does not exist"
      end
    end
  end

  test 'every skill follows the open Agent Skills format' do
    skills = SKILLS.directory? ? SKILLS.children.select(&:directory?) : []
    assert skills.any?, 'no skill folders under .agents/skills'
    skills.each do |dir|
      file = dir.join('SKILL.md')
      assert file.file?, "#{dir.basename} has no SKILL.md"
      parts = file.read.match(/\A---\n(.*?)\n---\n(.*)\z/m)
      assert parts, "#{dir.basename}/SKILL.md must start with YAML frontmatter between --- lines"
      meta = YAML.safe_load(parts[1])
      assert_kind_of Hash, meta
      extra = meta.keys - STANDARD_FIELDS
      assert_empty extra, "#{dir.basename}: fields outside the open standard: #{extra.join(', ')}"
      name = meta['name'].to_s
      assert name.match?(SKILL_NAME) && name.length <= 64, "#{dir.basename}: invalid name #{name.inspect}"
      assert_equal dir.basename.to_s, name, 'a skill name must equal its folder name'
      assert (1..1024).cover?(meta['description'].to_s.strip.length), "#{name}: description must be 1-1024 characters"
      assert meta['compatibility'].to_s.length <= 500, "#{name}: compatibility is over 500 characters"
      assert parts[2].lines.size < 500, "#{name}: SKILL.md is too long; move detail into references/"
    end
  end

  test 'agent files contain no secrets' do
    assert agent_files.any?, 'no agent files to scan'
    agent_files.each do |file|
      assert_no_match SECRET, file.read, "#{file.relative_path_from(ROOT)} looks like it holds a secret"
    end
  end

  private

  def agent_files
    skill_files = Dir.glob(SKILLS.join('**/*').to_s).map { |path| Pathname(path) }
    [AGENTS, *skill_files].select(&:file?)
  end
end
