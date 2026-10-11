"""Script quản lý tài khoản chạy trên máy chủ:

- python -m app.users.create --email <email> --role admin|user [--display-name ...]
  [--password ... | --password-stdin]
  (cách duy nhất tạo tài khoản admin; admin được sinh secret TOTP và in mã QR)
- python -m app.users.set_password --email <email> [--password ... | --password-stdin] (thu hồi mọi phiên)
- python -m app.users.totp reset|show|verify --email <email> (đặt lại, in lại, kiểm mã TOTP của admin)
- python -m app.users.reset_totp --email <email> (tên gọi khác của `totp reset`)

Kết nối CSDL theo DATABASE_URL (role dub_app); SECRET_KEY phải giống API để mã hoá secret TOTP.
"""
