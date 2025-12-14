# powerful_remote_server.py
import socket
import threading
import json
import os
import subprocess
import platform
import sys
import time
import hashlib
import logging
from datetime import datetime
import ctypes
import win32api  # فقط على Windows
import pyautogui
from PIL import ImageGrab
import base64
import io

# إعداد السجل
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('remote_server.log'),
        logging.StreamHandler()
    ]
)

class SecureRemoteServer:
    def __init__(self, host='0.0.0.0', port=9999):
        self.host = host
        self.port = port
        self.server_socket = None
        self.running = False
        
        # نظام المستخدمين والصلاحيات
        self.users = {
            'admin': {
                'password': self.hash_password('Admin@123'),
                'permissions': ['full_control', 'file_system', 'process_control', 
                              'system_control', 'network', 'remote_desktop']
            },
            'user': {
                'password': self.hash_password('User@123'),
                'permissions': ['file_system', 'view_processes']
            },
            'guest': {
                'password': self.hash_password('Guest@123'),
                'permissions': ['view_only']
            }
        }
        
        # العملاء المتصلون
        self.clients = {}
        
        # نظام تسجيل النشاط
        self.activity_log = []
        
        # قوائم سوداء للعمليات الخطرة
        self.blacklisted_commands = [
            'format', 'rm -rf /', 'del /f /s /q c:\\',
            'shutdown -s -t 0', 'wmic diskdrive delete'
        ]
        
        # جلسات نشطة
        self.sessions = {}
        
        logging.info(f"✅ خادم التحكم عن بعد مع الصلاحيات جاهز")
        logging.info(f"📊 المستخدمون المسجلون: {list(self.users.keys())}")
    
    def hash_password(self, password):
        """تشفير كلمة المرور"""
        return hashlib.sha256(password.encode()).hexdigest()
    
    def verify_password(self, username, password):
        """التحقق من كلمة المرور"""
        if username in self.users:
            hashed_input = self.hash_password(password)
            return hashed_input == self.users[username]['password']
        return False
    
    def check_permission(self, username, permission):
        """التحقق من الصلاحية"""
        if username not in self.users:
            return False
        return permission in self.users[username]['permissions'] or 'full_control' in self.users[username]['permissions']
    
    def start(self):
        """بدء تشغيل الخادم"""
        try:
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(10)
            self.running = True
            
            logging.info(f"🚀 الخادم يعمل على {self.host}:{self.port}")
            logging.info(f"🔐 كلمات المرور الافتراضية:")
            logging.info(f"   👑 admin: Admin@123")
            logging.info(f"   👤 user: User@123")
            logging.info(f"   👥 guest: Guest@123")
            logging.info(f"📡 في انتظار الاتصالات...\n")
            
            # بدء قبول الاتصالات
            accept_thread = threading.Thread(target=self.accept_connections, daemon=True)
            accept_thread.start()
            
            # واجهة إدارة الخادم
            self.admin_console()
            
        except Exception as e:
            logging.error(f"❌ خطأ في بدء الخادم: {e}")
    
    def accept_connections(self):
        """قبول الاتصالات الجديدة"""
        while self.running:
            try:
                client_socket, client_address = self.server_socket.accept()
                
                # إنشاء معرف فريد للعميل
                client_id = f"{client_address[0]}:{client_address[1]}_{int(time.time())}"
                
                self.clients[client_id] = {
                    'socket': client_socket,
                    'address': client_address,
                    'authenticated': False,
                    'username': None,
                    'permissions': [],
                    'login_time': time.time(),
                    'last_activity': time.time()
                }
                
                logging.info(f"📱 اتصال جديد: {client_id}")
                
                # بدء thread للعميل
                client_thread = threading.Thread(
                    target=self.handle_client,
                    args=(client_socket, client_address, client_id),
                    daemon=True
                )
                client_thread.start()
                
            except Exception as e:
                if self.running:
                    logging.error(f"❌ خطأ في قبول الاتصال: {e}")
    
    def handle_client(self, client_socket, client_address, client_id):
        """إدارة اتصال العميل"""
        try:
            # إرسال رسالة ترحيب
            welcome_msg = {
                'type': 'welcome',
                'message': 'مرحباً بخادم التحكم عن بعد',
                'requires_auth': True
            }
            self.send_to_client(client_id, welcome_msg)
            
            buffer = ""
            while self.running:
                try:
                    # استقبال البيانات
                    data = client_socket.recv(4096)
                    if not data:
                        break
                    
                    buffer += data.decode('utf-8')
                    
                    # محاولة تحليل JSON
                    while '\n' in buffer:
                        json_str, buffer = buffer.split('\n', 1)
                        
                        if json_str.strip():
                            command = json.loads(json_str)
                            response = self.process_command(command, client_id)
                            self.send_to_client(client_id, response)
                            
                except json.JSONDecodeError:
                    self.send_to_client(client_id, {
                        'type': 'error',
                        'message': 'تنسيق بيانات غير صالح'
                    })
                except Exception as e:
                    logging.error(f"❌ خطأ في معالجة الأمر: {e}")
                    break
                    
        except Exception as e:
            logging.error(f"❌ خطأ مع العميل {client_id}: {e}")
        finally:
            # تسجيل الخروج
            self.logout_client(client_id)
    
    def process_command(self, command, client_id):
        """معالجة الأوامر مع التحقق من الصلاحيات"""
        cmd_type = command.get('type', '')
        data = command.get('data', {})
        
        # تسجيل النشاط
        self.log_activity(client_id, cmd_type, data)
        
        # التحقق من المصادقة
        if not self.clients[client_id]['authenticated'] and cmd_type != 'login':
            return {
                'type': 'error',
                'message': 'غير مصرح. يلزم تسجيل الدخول.'
            }
        
        # الحصول على معلومات المستخدم
        username = self.clients[client_id]['username']
        
        # معالجة الأوامر بناءً على الصلاحيات
        handlers = {
            'login': self.handle_login,
            'system_info': self.get_system_info,
            'execute_command': lambda d, c: self.execute_system_command(d, c, username),
            'file_operations': lambda d, c: self.handle_file_operations(d, c, username),
            'process_management': lambda d, c: self.manage_processes(d, c, username),
            'network_operations': lambda d, c: self.network_operations(d, c, username),
            'remote_desktop': lambda d, c: self.remote_desktop_control(d, c, username),
            'system_control': lambda d, c: self.control_system(d, c, username),
            'registry_edit': lambda d, c: self.edit_registry(d, c, username),
            'user_management': lambda d, c: self.manage_users(d, c, username),
            'service_control': lambda d, c: self.control_services(d, c, username),
            'task_scheduler': lambda d, c: self.schedule_tasks(d, c, username),
            'get_logs': lambda d, c: self.get_activity_logs(d, c, username)
        }
        
        handler = handlers.get(cmd_type)
        if handler:
            return handler(data, client_id)
        else:
            return {'type': 'error', 'message': 'أمر غير معروف'}
    
    def handle_login(self, data, client_id):
        """معالجة تسجيل الدخول"""
        username = data.get('username', '')
        password = data.get('password', '')
        
        if self.verify_password(username, password):
            self.clients[client_id]['authenticated'] = True
            self.clients[client_id]['username'] = username
            self.clients[client_id]['permissions'] = self.users[username]['permissions']
            
            # إنشاء جلسة
            session_token = hashlib.sha256(f"{username}{time.time()}".encode()).hexdigest()[:16]
            self.sessions[session_token] = {
                'username': username,
                'client_id': client_id,
                'login_time': time.time()
            }
            
            logging.info(f"✅ {username} سجل الدخول من {client_id}")
            
            return {
                'type': 'login_response',
                'success': True,
                'message': 'تم تسجيل الدخول بنجاح',
                'username': username,
                'permissions': self.users[username]['permissions'],
                'session_token': session_token
            }
        else:
            logging.warning(f"❌ محاولة تسجيل دخول فاشلة: {username}")
            return {
                'type': 'login_response',
                'success': False,
                'message': 'اسم المستخدم أو كلمة المرور غير صحيحة'
            }
    
    def execute_system_command(self, data, client_id, username):
        """تنفيذ أوامر النظام"""
        if not self.check_permission(username, 'full_control'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        command = data.get('command', '')
        
        # التحقق من الأوامر الخطرة
        for blacklisted in self.blacklisted_commands:
            if blacklisted in command.lower():
                logging.warning(f"🚨 محاولة تنفيذ أمر خطير من {username}: {command}")
                return {'type': 'error', 'message': 'الأمر محظور لأسباب أمنية'}
        
        try:
            # تنفيذ الأمر مع وقت انتظار
            timeout = min(data.get('timeout', 30), 300)  # حد أقصى 5 دقائق
            
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding='utf-8',
                errors='ignore'
            )
            
            logging.info(f"⚡ {username} نفذ الأمر: {command[:50]}...")
            
            return {
                'type': 'command_result',
                'success': result.returncode == 0,
                'output': result.stdout,
                'error': result.stderr,
                'returncode': result.returncode
            }
            
        except subprocess.TimeoutExpired:
            return {'type': 'error', 'message': 'انتهت مهلة تنفيذ الأمر'}
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def handle_file_operations(self, data, client_id, username):
        """عمليات الملفات"""
        if not self.check_permission(username, 'file_system'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        operation = data.get('operation', '')
        
        if operation == 'list':
            path = data.get('path', os.getcwd())
            return self.list_files(path)
        elif operation == 'read':
            path = data.get('path', '')
            return self.read_file(path)
        elif operation == 'write':
            if not self.check_permission(username, 'full_control'):
                return {'type': 'error', 'message': 'غير مصرح للكتابة'}
            path = data.get('path', '')
            content = data.get('content', '')
            return self.write_file(path, content)
        elif operation == 'delete':
            if not self.check_permission(username, 'full_control'):
                return {'type': 'error', 'message': 'غير مصرح للحذف'}
            path = data.get('path', '')
            return self.delete_file(path)
        elif operation == 'execute':
            path = data.get('path', '')
            return self.execute_file(path)
        else:
            return {'type': 'error', 'message': 'عملية غير معروفة'}
    
    def list_files(self, path):
        """عرض محتويات المجلد"""
        try:
            if not os.path.exists(path):
                return {'type': 'error', 'message': 'المسار غير موجود'}
            
            items = os.listdir(path)
            files = []
            folders = []
            
            for item in items:
                item_path = os.path.join(path, item)
                stat = os.stat(item_path)
                
                item_info = {
                    'name': item,
                    'is_dir': os.path.isdir(item_path),
                    'size': stat.st_size,
                    'modified': stat.st_mtime,
                    'created': stat.st_ctime,
                    'permissions': oct(stat.st_mode)[-3:]
                }
                
                if item_info['is_dir']:
                    folders.append(item_info)
                else:
                    files.append(item_info)
            
            return {
                'type': 'file_list',
                'path': path,
                'folders': folders,
                'files': files
            }
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def read_file(self, path):
        """قراءة ملف"""
        try:
            with open(path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            return {
                'type': 'file_content',
                'path': path,
                'content': content,
                'size': len(content)
            }
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def write_file(self, path, content):
        """كتابة إلى ملف"""
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            return {'type': 'success', 'message': f'تم الكتابة إلى {path}'}
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def delete_file(self, path):
        """حذف ملف"""
        try:
            if os.path.isdir(path):
                os.rmdir(path)
            else:
                os.remove(path)
            
            return {'type': 'success', 'message': f'تم حذف {path}'}
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def execute_file(self, path):
        """تنفيذ ملف"""
        try:
            if platform.system() == 'Windows':
                os.startfile(path)
            elif platform.system() == 'Darwin':
                subprocess.run(['open', path])
            else:
                subprocess.run(['xdg-open', path])
            
            return {'type': 'success', 'message': f'تم تنفيذ {path}'}
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def manage_processes(self, data, client_id, username):
        """إدارة العمليات"""
        if not self.check_permission(username, 'process_control'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        action = data.get('action', '')
        
        try:
            if action == 'list':
                import psutil
                processes = []
                for proc in psutil.process_iter(['pid', 'name', 'username', 'cpu_percent', 'memory_percent']):
                    try:
                        processes.append(proc.info)
                    except:
                        continue
                
                return {
                    'type': 'process_list',
                    'processes': processes
                }
            
            elif action == 'kill':
                pid = data.get('pid')
                import psutil
                process = psutil.Process(pid)
                process.terminate()
                
                return {'type': 'success', 'message': f'تم إنهاء العملية {pid}'}
            
            elif action == 'start':
                command = data.get('command', '')
                subprocess.Popen(command, shell=True)
                
                return {'type': 'success', 'message': f'تم بدء العملية'}
            
            else:
                return {'type': 'error', 'message': 'عملية غير معروفة'}
                
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def control_system(self, data, client_id, username):
        """التحكم في النظام"""
        if not self.check_permission(username, 'system_control'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        action = data.get('action', '')
        
        try:
            if action == 'shutdown':
                if platform.system() == 'Windows':
                    os.system('shutdown /s /t 60')
                else:
                    os.system('shutdown -h +1')
                
                return {'type': 'success', 'message': 'سيتم إيقاف التشغيل خلال دقيقة'}
            
            elif action == 'restart':
                if platform.system() == 'Windows':
                    os.system('shutdown /r /t 60')
                else:
                    os.system('shutdown -r +1')
                
                return {'type': 'success', 'message': 'سيتم إعادة التشغيل خلال دقيقة'}
            
            elif action == 'lock':
                if platform.system() == 'Windows':
                    ctypes.windll.user32.LockWorkStation()
                elif platform.system() == 'Darwin':
                    os.system('/System/Library/CoreServices/Menu\\ Extras/User.menu/Contents/Resources/CGSession -suspend')
                else:
                    os.system('gnome-screensaver-command -l')
                
                return {'type': 'success', 'message': 'تم قفل الشاشة'}
            
            elif action == 'logout':
                if platform.system() == 'Windows':
                    os.system('shutdown /l')
                else:
                    os.system('pkill -KILL -u $USER')
                
                return {'type': 'success', 'message': 'تم تسجيل الخروج'}
            
            else:
                return {'type': 'error', 'message': 'عملية غير معروفة'}
                
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def remote_desktop_control(self, data, client_id, username):
        """التحكم في سطح المكتب عن بعد"""
        if not self.check_permission(username, 'remote_desktop'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        action = data.get('action', '')
        
        if action == 'screenshot':
            try:
                screenshot = ImageGrab.grab()
                img_byte_arr = io.BytesIO()
                screenshot.save(img_byte_arr, format='PNG')
                img_base64 = base64.b64encode(img_byte_arr.getvalue()).decode('utf-8')
                
                return {
                    'type': 'screenshot',
                    'image': img_base64,
                    'timestamp': time.time()
                }
            except Exception as e:
                return {'type': 'error', 'message': f'خطأ: {str(e)}'}
        
        elif action == 'mouse':
            x = data.get('x', 0)
            y = data.get('y', 0)
            button = data.get('button', 'left')
            mouse_action = data.get('mouse_action', 'click')
            
            try:
                import pyautogui
                pyautogui.moveTo(x, y)
                
                if mouse_action == 'click':
                    pyautogui.click(button=button)
                elif mouse_action == 'double':
                    pyautogui.doubleClick(button=button)
                elif mouse_action == 'right_click':
                    pyautogui.rightClick()
                
                return {'type': 'success', 'message': f'تم {mouse_action} عند ({x}, {y})'}
            except Exception as e:
                return {'type': 'error', 'message': f'خطأ: {str(e)}'}
        
        elif action == 'keyboard':
            keys = data.get('keys', '')
            try:
                import pyautogui
                pyautogui.write(keys)
                return {'type': 'success', 'message': f'تم إدخال: {keys}'}
            except Exception as e:
                return {'type': 'error', 'message': f'خطأ: {str(e)}'}
        
        else:
            return {'type': 'error', 'message': 'عملية غير معروفة'}
    
    def edit_registry(self, data, client_id, username):
        """تعديل الريجستري (Windows فقط)"""
        if not self.check_permission(username, 'full_control'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        if platform.system() != 'Windows':
            return {'type': 'error', 'message': 'هذه الميزة متاحة فقط على Windows'}
        
        try:
            import winreg
            
            action = data.get('action', '')
            key = data.get('key', '')
            value_name = data.get('value_name', '')
            value_data = data.get('value_data', '')
            value_type = data.get('value_type', winreg.REG_SZ)
            
            if action == 'read':
                registry_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ)
                value, regtype = winreg.QueryValueEx(registry_key, value_name)
                winreg.CloseKey(registry_key)
                
                return {
                    'type': 'registry_value',
                    'value': str(value),
                    'type': regtype
                }
            
            elif action == 'write':
                registry_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_WRITE)
                winreg.SetValueEx(registry_key, value_name, 0, value_type, value_data)
                winreg.CloseKey(registry_key)
                
                return {'type': 'success', 'message': 'تم تحديث الريجستري'}
            
            else:
                return {'type': 'error', 'message': 'عملية غير معروفة'}
                
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def manage_users(self, data, client_id, username):
        """إدارة المستخدمين"""
        if not self.check_permission(username, 'full_control'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        action = data.get('action', '')
        
        if action == 'add_user':
            new_username = data.get('username', '')
            new_password = data.get('password', '')
            permissions = data.get('permissions', [])
            
            if new_username in self.users:
                return {'type': 'error', 'message': 'المستخدم موجود بالفعل'}
            
            self.users[new_username] = {
                'password': self.hash_password(new_password),
                'permissions': permissions
            }
            
            logging.info(f"👤 {username} أضاف المستخدم: {new_username}")
            
            return {'type': 'success', 'message': f'تم إضافة المستخدم {new_username}'}
        
        elif action == 'list_users':
            users_list = []
            for user, info in self.users.items():
                users_list.append({
                    'username': user,
                    'permissions': info['permissions']
                })
            
            return {
                'type': 'users_list',
                'users': users_list
            }
        
        else:
            return {'type': 'error', 'message': 'عملية غير معروفة'}
    
    def network_operations(self, data, client_id, username):
        """عمليات الشبكة"""
        if not self.check_permission(username, 'network'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        action = data.get('action', '')
        
        try:
            if action == 'scan_ports':
                target = data.get('target', '127.0.0.1')
                ports = data.get('ports', [80, 443, 22, 21, 25])
                
                open_ports = []
                for port in ports:
                    try:
                        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                        sock.settimeout(1)
                        result = sock.connect_ex((target, port))
                        if result == 0:
                            open_ports.append(port)
                        sock.close()
                    except:
                        pass
                
                return {
                    'type': 'port_scan',
                    'target': target,
                    'open_ports': open_ports
                }
            
            elif action == 'get_connections':
                import psutil
                connections = []
                for conn in psutil.net_connections():
                    connections.append({
                        'fd': conn.fd,
                        'family': conn.family,
                        'type': conn.type,
                        'laddr': conn.laddr,
                        'raddr': conn.raddr,
                        'status': conn.status,
                        'pid': conn.pid
                    })
                
                return {
                    'type': 'network_connections',
                    'connections': connections[:50]  # أول 50 اتصال
                }
            
            else:
                return {'type': 'error', 'message': 'عملية غير معروفة'}
                
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def control_services(self, data, client_id, username):
        """التحكم في الخدمات"""
        if not self.check_permission(username, 'full_control'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        if platform.system() != 'Windows':
            return {'type': 'error', 'message': 'هذه الميزة متاحة فقط على Windows'}
        
        action = data.get('action', '')
        service_name = data.get('service_name', '')
        
        try:
            if action == 'start':
                os.system(f'net start "{service_name}"')
            elif action == 'stop':
                os.system(f'net stop "{service_name}"')
            elif action == 'restart':
                os.system(f'net stop "{service_name}" && net start "{service_name}"')
            else:
                return {'type': 'error', 'message': 'عملية غير معروفة'}
            
            return {'type': 'success', 'message': f'تم {action} الخدمة {service_name}'}
            
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def schedule_tasks(self, data, client_id, username):
        """جدولة المهام"""
        if not self.check_permission(username, 'full_control'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        action = data.get('action', '')
        
        try:
            if action == 'create':
                task_name = data.get('task_name', '')
                command = data.get('command', '')
                schedule = data.get('schedule', 'DAILY')
                
                if platform.system() == 'Windows':
                    cmd = f'schtasks /create /tn "{task_name}" /tr "{command}" /sc {schedule}'
                    os.system(cmd)
                else:
                    # Linux/Mac - إضافة إلى crontab
                    cron_line = f"0 0 * * * {command}  # {task_name}"
                    with open('/tmp/temp_cron', 'w') as f:
                        f.write(cron_line)
                    os.system('crontab /tmp/temp_cron')
                
                return {'type': 'success', 'message': f'تم إنشاء المهمة {task_name}'}
            
            else:
                return {'type': 'error', 'message': 'عملية غير معروفة'}
                
        except Exception as e:
            return {'type': 'error', 'message': f'خطأ: {str(e)}'}
    
    def get_system_info(self, data, client_id, username):
        """الحصول على معلومات النظام"""
        import psutil
        import platform
        
        info = {
            'system': platform.system(),
            'node': platform.node(),
            'release': platform.release(),
            'version': platform.version(),
            'machine': platform.machine(),
            'processor': platform.processor(),
            'cpu_count': psutil.cpu_count(),
            'cpu_percent': psutil.cpu_percent(interval=1),
            'memory': {
                'total': psutil.virtual_memory().total,
                'available': psutil.virtual_memory().available,
                'percent': psutil.virtual_memory().percent
            },
            'disk': {},
            'users': [user._asdict() for user in psutil.users()],
            'boot_time': psutil.boot_time()
        }
        
        # معلومات الأقراص
        for partition in psutil.disk_partitions():
            try:
                usage = psutil.disk_usage(partition.mountpoint)
                info['disk'][partition.device] = {
                    'total': usage.total,
                    'used': usage.used,
                    'free': usage.free,
                    'percent': usage.percent
                }
            except:
                pass
        
        return {
            'type': 'system_info',
            'info': info
        }
    
    def get_activity_logs(self, data, client_id, username):
        """الحصول على سجل النشاط"""
        if not self.check_permission(username, 'full_control'):
            return {'type': 'error', 'message': 'غير مصرح'}
        
        limit = min(data.get('limit', 100), 1000)
        
        return {
            'type': 'activity_logs',
            'logs': self.activity_log[-limit:],
            'total': len(self.activity_log)
        }
    
    def log_activity(self, client_id, command, data):
        """تسجيل النشاط"""
        username = self.clients[client_id]['username'] if client_id in self.clients else 'غير مصادق'
        
        log_entry = {
            'timestamp': datetime.now().isoformat(),
            'client_id': client_id,
            'username': username,
            'command': command,
            'data': {k: v for k, v in data.items() if k not in ['password', 'content']},  # حذف البيانات الحساسة
            'ip': self.clients[client_id]['address'][0] if client_id in self.clients else 'N/A'
        }
        
        self.activity_log.append(log_entry)
        
        # حفظ في ملف
        try:
            with open('activity.log', 'a') as f:
                f.write(json.dumps(log_entry) + '\n')
        except:
            pass
    
    def send_to_client(self, client_id, data):
        """إرسال بيانات للعميل"""
        try:
            if client_id in self.clients:
                json_data = json.dumps(data) + '\n'
                self.clients[client_id]['socket'].send(json_data.encode('utf-8'))
        except Exception as e:
            logging.error(f"❌ خطأ في إرسال بيانات لـ{client_id}: {e}")
    
    def logout_client(self, client_id):
        """تسجيل خروج العميل"""
        if client_id in self.clients:
            username = self.clients[client_id]['username']
            
            # إغلاق الاتصال
            try:
                self.clients[client_id]['socket'].close()
            except:
                pass
            
            # تسجيل الخروج
            logging.info(f"📴 {username or 'غير مصادق'} انقطع: {client_id}")
            
            # إزالة من القوائم
            del self.clients[client_id]
            
            # تنظيف الجلسات
            for token, session in list(self.sessions.items()):
                if session['client_id'] == client_id:
                    del self.sessions[token]
    
    def admin_console(self):
        """واجهة إدارة الخادم"""
        while self.running:
            try:
                cmd = input("\n[Admin Console] $ ").strip()
                
                if cmd == 'status':
                    print(f"\n📊 حالة الخادم:")
                    print(f"  🔗 العملاء المتصلون: {len(self.clients)}")
                    print(f"  📝 النشاط المسجل: {len(self.activity_log)} سجل")
                    print(f"  👥 المستخدمون: {len(self.users)}")
                    print(f"  🔑 الجلسات النشطة: {len(self.sessions)}")
                
                elif cmd == 'users':
                    print("\n👥 المستخدمون المسجلون:")
                    for user, info in self.users.items():
                        print(f"  {user}: {info['permissions']}")
                
                elif cmd == 'clients':
                    print(f"\n🔗 العملاء المتصلون ({len(self.clients)}):")
                    for client_id, info in self.clients.items():
                        status = "✅ مصادق" if info['authenticated'] else "❌ غير مصادق"
                        print(f"  {client_id} - {info['username'] or 'غير مصادق'} - {status}")
                
                elif cmd == 'logs':
                    limit = input("عدد السجلات (افتراضي 10): ").strip()
                    limit = int(limit) if limit.isdigit() else 10
                    
                    print(f"\n📝 آخر {limit} نشاط:")
                    for log in self.activity_log[-limit:]:
                        print(f"  [{log['timestamp']}] {log['username']}: {log['command']}")
                
                elif cmd == 'kick':
                    client_id = input("معرف العميل: ").strip()
                    if client_id in self.clients:
                        self.logout_client(client_id)
                        print(f"✅ تم فصل {client_id}")
                    else:
                        print("❌ العميل غير موجود")
                
                elif cmd == 'broadcast':
                    message = input("الرسالة: ").strip()
                    for client_id in list(self.clients.keys()):
                        self.send_to_client(client_id, {
                            'type': 'notification',
                            'message': f'📢 من المشرف: {message}'
                        })
                    print(f"✅ تم إرسال الرسالة لـ {len(self.clients)} عميل")
                
                elif cmd == 'shutdown':
                    print("\n⚠️  إيقاف الخادم...")
                    self.running = False
                    
                    # إغلاق جميع الاتصالات
                    for client_id in list(self.clients.keys()):
                        self.logout_client(client_id)
                    
                    if self.server_socket:
                        self.server_socket.close()
                    
                    print("✅ تم إيقاف الخادم")
                    break
                
                elif cmd == 'help':
                    print("\n❓ الأوامر المتاحة:")
                    print("  status     - عرض حالة الخادم")
                    print("  users      - عرض المستخدمين")
                    print("  clients    - عرض العملاء المتصلين")
                    print("  logs       - عرض سجل النشاط")
                    print("  kick       - فصل عميل")
                    print("  broadcast  - إرسال رسالة للجميع")
                    print("  shutdown   - إيقاف الخادم")
                    print("  help       - عرض هذه المساعدة")
                
                elif cmd == '':
                    continue
                
                else:
                    print("❌ أمر غير معروف. اكتب 'help' للمساعدة")
                    
            except KeyboardInterrupt:
                print("\n\n⚠️  تم الضغط على Ctrl+C")
                self.running = False
                break
            except Exception as e:
                print(f"❌ خطأ: {e}")

if __name__ == '__main__':
    # تحقق من المكتبات المطلوبة
    required = ['pyautogui', 'pillow', 'psutil']
    missing = []
    
    for lib in required:
        try:
            __import__(lib)
        except ImportError:
            missing.append(lib)
    
    if missing:
        print(f"\n⚠️  المكتبات التالية غير مثبتة:")
        for lib in missing:
            print(f"  - {lib}")
        
        install = input("\nهل تريد تثبيتها الآن؟ (y/n): ")
        if install.lower() == 'y':
            import subprocess
            subprocess.check_call([sys.executable, "-m", "pip", "install"] + missing)
            print("✅ تم التثبيت بنجاح!")
            time.sleep(2)
    
    # بدء الخادم
    print("\n" + "="*60)
    print("🚨 خادم التحكم عن بعد مع الصلاحيات الكاملة")
    print("⚠️  تحذير: هذا الخادم يعطي صلاحيات خطيرة!")
    print("="*60)
    
    confirm = input("\nهل أنت متأكد من بدء الخادم؟ (y/n): ")
    if confirm.lower() == 'y':
        server = SecureRemoteServer()
        server.start()
    else:
        print("❌ تم إلغاء التشغيل")