"""Identity and authorization domain.

The domain owns the database-backed resolution of a user's permissions
(``identity_service``). The pure precedence algebra it builds on stays in
``core.permissions``, because ``core`` may not import ``model``.
"""
