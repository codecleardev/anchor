require 'openssl'
require 'securerandom'

# This lesson adds no gem, so passwords use OpenSSL's PBKDF2 here.
# In a normal Rails 8 app use has_secure_password with the bcrypt gem
# (or bin/rails generate authentication) and User.authenticate_by.
class User < ApplicationRecord
  has_many :memberships
  has_many :tickets
  normalizes :email, with: ->(email) { email.strip.downcase }
  validates :email, :password_digest, presence: true
  validates :email, uniqueness: true
  # OWASP's current minimum work factor for PBKDF2-HMAC-SHA256.
  ITERATIONS = 600_000
  # Checked when no user has the email, so both paths do the same expensive work.
  UNKNOWN_USER_DIGEST = [SecureRandom.hex(16), '0' * 64].join(':')

  def self.authenticate_by_email(email, password)
    user = find_by(email: email.to_s)  # normalizes also applies to this lookup
    candidate = user || new(password_digest: UNKNOWN_USER_DIGEST)
    verified = candidate.authenticate(password)
    user if user && verified
  end

  def password=(value)
    raise ArgumentError, 'password_length' unless value.is_a?(String) && value.bytesize.between?(12, 128)
    salt = SecureRandom.hex(16)
    digest = OpenSSL::PKCS5.pbkdf2_hmac(value, salt, ITERATIONS, 32, 'sha256').unpack1('H*')
    self.password_digest = [salt, digest].join(':')
  end

  def authenticate(value)
    return false unless value.is_a?(String) && value.bytesize.between?(12, 128)
    salt, expected = password_digest.to_s.split(':', 2)
    return false unless salt&.match?(/\A[0-9a-f]{32}\z/) && expected&.match?(/\A[0-9a-f]{64}\z/)
    actual = OpenSSL::PKCS5.pbkdf2_hmac(value, salt, ITERATIONS, 32, 'sha256').unpack1('H*')
    ActiveSupport::SecurityUtils.secure_compare(actual, expected) && self
  end
end
