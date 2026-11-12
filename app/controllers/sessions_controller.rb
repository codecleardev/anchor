class SessionsController < ApplicationController
  protect_from_forgery with: :exception
  # Ten attempts per client every three minutes; the cache store holds the counters.
  rate_limit to: 10, within: 3.minutes, only: :create, with: -> { head :too_many_requests }

  def create
    user = User.authenticate_by_email(params[:email], params[:password])
    member = user&.memberships&.find_by(organization_id: params[:organization_id])
    return head :unauthorized unless member
    reset_session
    session[:user_id] = user.id
    session[:membership_id] = member.id
    head :no_content
  end

  def destroy
    reset_session
    head :no_content
  end
end
