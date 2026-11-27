# ---- file: modules/user_manager/user_coordinator.py ----
class UserCoordinator:
    def __init__(self, user_manager):
        self.user_manager = user_manager

    def create_user(self, username, email):
        if self.user_manager.is_username_taken(username):
            raise ValueError("Username already taken")
        if self.user_manager.is_email_registered(email):
            raise ValueError("Email already registered")
        return self.user_manager.add_user(username, email)

    def delete_user(self, user_id):
        if not self.user_manager.user_exists(user_id):
            raise ValueError("User does not exist")
        return self.user_manager.remove_user(user_id)

    def update_user_email(self, user_id, new_email):
        if not self.user_manager.user_exists(user_id):
            raise ValueError("User does not exist")
        if self.user_manager.is_email_registered(new_email):
            raise ValueError("Email already registered")
        return self.user_manager.update_email(user_id, new_email)