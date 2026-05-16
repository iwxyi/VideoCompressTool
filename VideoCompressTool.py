import os
import shutil
import time
import subprocess
import json
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QPushButton, QVBoxLayout,
    QWidget, QLabel, QFileDialog, QHBoxLayout, QSpinBox,
    QDoubleSpinBox, QCheckBox, QTreeWidget, QTreeWidgetItem,
    QHeaderView, QStyle, QProgressBar, QMessageBox,
    QStatusBar, QTreeWidgetItemIterator, QComboBox
)
from PyQt6.QtCore import (
    Qt, QThread, pyqtSignal, QSize, QTimer
)
from PyQt6.QtGui import QColor, QPixmap, QAction  # 从 QtGui 导入 QAction
import platform
import datetime
import sqlite3  # 添加 sqlite3 导入
import multiprocessing
import sys


# 压缩方案配置（带详细对比信息）
COMPRESSION_SCHEMES = {
    'fast': {
        'name': '快速压缩',
        'description': '速度快，省CPU，发热少',
        'preset': 'ultrafast',
        'crf': 23,
        'codec': 'libx264',
        'use_hardware': False,
        'speed': '★★★★★',
        'quality_display': '★★★☆☆',
        'cpu_usage': '低',
        'compression': '30%',
        'scene': '日常备份、快速处理',
    },
    'balanced': {
        'name': '均衡模式',
        'description': '速度和画质平衡',
        'preset': 'medium',
        'crf': 20,
        'codec': 'libx264',
        'use_hardware': False,
        'speed': '★★★☆☆',
        'quality_display': '★★★★☆',
        'cpu_usage': '中',
        'compression': '50%',
        'scene': '日常分享（推荐）',
    },
    'high_quality': {
        'name': '高质量',
        'description': '画质更好，体积更小，速度较慢',
        'preset': 'slow',
        'crf': 18,
        'codec': 'libx264',
        'use_hardware': False,
        'speed': '★★☆☆☆',
        'quality_display': '★★★★★',
        'cpu_usage': '高',
        'compression': '60%',
        'scene': '高质量存档、重要素材',
    },
    'hevc': {
        'name': 'H.265高效',
        'description': '压缩率最高，适合存档，速度慢',
        'preset': 'medium',
        'crf': 23,
        'codec': 'libx265',
        'use_hardware': False,
        'speed': '★★☆☆☆',
        'quality_display': '★★★★★',
        'cpu_usage': '高',
        'compression': '70%',
        'scene': '长期存档、节省空间',
    },
}

# 硬件加速方案配置
HARDWARE_SCHEMES = {
    'videotoolbox_h264': {
        'name': '硬件加速 H.264',
        'description': 'Mac专用，速度最快，CPU占用最低',
        'codec': 'h264_videotoolbox',
        'quality': 75,
        'use_hardware': True,
        'speed': '★★★★★',
        'quality_display': '★★★★☆',
        'cpu_usage': '极低',
        'compression': '40%',
        'scene': 'Mac日常使用、快速处理',
    },
    'videotoolbox_hevc': {
        'name': '硬件加速 H.265',
        'description': 'Mac专用，高压缩+硬件加速',
        'codec': 'hevc_videotoolbox',
        'quality': 75,
        'use_hardware': True,
        'speed': '★★★★★',
        'quality_display': '★★★★★',
        'cpu_usage': '极低',
        'compression': '65%',
        'scene': 'Mac存档、最佳选择',
    },
}

# 检测系统是否支持硬件加速
def check_hardware_acceleration():
    """检测系统支持的硬件加速方案"""
    schemes = {}

    # 检测 macOS VideoToolbox
    if platform.system() == 'Darwin':
        result = subprocess.run(
            ['ffmpeg', '-hide_banner', '-encoders'],
            capture_output=True, text=True
        )
        if 'h264_videotoolbox' in result.stdout:
            schemes['videotoolbox_h264'] = HARDWARE_SCHEMES['videotoolbox_h264'].copy()
        if 'hevc_videotoolbox' in result.stdout:
            schemes['videotoolbox_hevc'] = HARDWARE_SCHEMES['videotoolbox_hevc'].copy()

    # 检测 NVIDIA NVENC (Windows/Linux)
    if platform.system() == 'Windows':
        result = subprocess.run(
            ['ffmpeg', '-hide_banner', '-encoders'],
            capture_output=True, text=True
        )
        if 'h264_nvenc' in result.stdout:
            schemes['nvenc_h264'] = {
                'name': 'NVIDIA硬件加速 H.264',
                'description': 'NVIDIA显卡加速，速度快',
                'codec': 'h264_nvenc',
                'preset': 'fast',
                'use_hardware': True,
                'speed': '★★★★★',
                'quality': '★★★★☆',
                'cpu_usage': '极低',
                'compression': '45%',
                'scene': 'NVIDIA显卡用户',
            }

    return schemes

# 获取所有可用的压缩方案
def get_all_compression_schemes():
    """获取所有可用的压缩方案"""
    schemes = COMPRESSION_SCHEMES.copy()
    hw_schemes = check_hardware_acceleration()
    schemes.update(hw_schemes)
    return schemes


"""
使用公式估算比特率（仅供参考）
有一个简单的估算公式：比特率（Mbps）=（分辨率宽度 × 分辨率高度 × 帧率 × 量化系数）/（1024×1024）。
其中量化系数可以根据视频质量要求来选择，一般在 0.07 - 0.15 之间。
例如，对于一个 1920×1080、30fps 的视频，如果希望画质较好，选择量化系数为 0.12，那么比特率大约为（1920×1080×30×0.12）/（1024×1024）≈7.3Mbps。
返回单位 bps
"""
def estimate_appropriate_bitrate(input_video_path, quantization_coef):
    # 获取视频的分辨率和帧率
    command = f'ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,duration,bit_rate -of json "{input_video_path}"'
    result = subprocess.run(command, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"获取视频信息失败：{result.stderr}")
        return 0, None, None, None
    
    try:
        data = json.loads(result.stdout)
        stream = data['streams'][0]
        width = int(stream['width'])
        height = int(stream['height'])
        frame_rate = eval(stream['r_frame_rate'])  # 处理类似 "30000/1001" 的格式
        duration = float(stream.get('duration', 0))
        current_bitrate = int(stream.get('bit_rate', 0))
        
        # 计算建议比特率
        bitrate = (width * height * frame_rate * quantization_coef)
        return bitrate, duration, current_bitrate, frame_rate
    except Exception as e:
        print(f"解析视频信息失败：{e}")
        return 0, None, None, None


class VideoCompressThread(QThread):
    progress_signal = pyqtSignal(dict)
    finished_signal = pyqtSignal()
    uncheck_item_signal = pyqtSignal(str)  # 信号：取消勾选指定的项目（传递文件路径）

    def __init__(self, folder_path, target_folder, delete_source, quantization_coef, tree_widget):
        super().__init__()
        self.folder_path = folder_path
        self.target_folder = target_folder
        self.delete_source = delete_source
        self.quantization_coef = quantization_coef
        self.tree = tree_widget
        self.is_running = True
        self.current_process = None
        # 跟踪正在取消勾选的文件路径，避免重复处理
        self._pending_uncheck_items = set()
        # 从主窗口获取当前设置的 CPU 核心数和压缩方案
        window = tree_widget.window()
        self.cpu_cores = window.cpu_spin.value() if window else max(1, multiprocessing.cpu_count() // 2)
        self.scheme_id, self.scheme = window.get_current_scheme() if window else ('balanced', COMPRESSION_SCHEMES['balanced'])

    def update_quantization_coef(self, new_coef):
        """更新量化系数"""
        self.quantization_coef = new_coef
        print(f"量化系数已更新为：{new_coef}")

    def update_cpu_cores(self, new_cores):
        """更新 CPU 核心数"""
        self.cpu_cores = new_cores
        print(f"CPU 核心数已更新为：{new_cores}")

    def update_scheme(self, scheme_id, scheme):
        """更新压缩方案"""
        self.scheme_id = scheme_id
        self.scheme = scheme
        print(f"压缩方案已更新为：{scheme.get('name', scheme_id)}")

    def build_ffmpeg_command(self, input_video_path, output_video_path, appropriate_bitrate):
        """根据当前方案构建 ffmpeg 命令"""
        command = ['ffmpeg', '-i', input_video_path]

        # 添加编码器参数
        codec = self.scheme.get('codec', 'libx264')

        if self.scheme.get('use_hardware'):
            # 硬件加速方案
            command.extend(['-vcodec', codec])
            if codec.endswith('videotoolbox'):
                # VideoToolbox 使用 quality 参数
                quality = self.scheme.get('quality', 75)
                command.extend(['-q:v', str(quality)])
            elif codec.endswith('nvenc'):
                # NVENC 使用 preset
                preset = self.scheme.get('preset', 'fast')
                command.extend(['-preset', preset])
        else:
            # 软件编码方案
            command.extend(['-vcodec', codec])

            # 添加 preset
            preset = self.scheme.get('preset', 'medium')
            command.extend(['-preset', preset])

            # 添加 CRF 参数（优先使用方案预设 CRF，fallback 到比特率）
            if 'crf' in self.scheme:
                # CRF 模式下，使用方案预设的 CRF 值
                crf = self.scheme.get('crf', 23)
                crf = max(0, min(51, crf))  # 限制在有效范围内
                command.extend(['-crf', str(crf)])
            else:
                # 使用比特率模式（量化系数用于比特率计算）
                command.extend(['-b:v', str(appropriate_bitrate)])

        # 通用参数
        command.extend([
            '-movflags', '+faststart',
            '-progress', 'pipe:1',
            '-nostats',
            '-loglevel', 'error',
            '-y',
        ])

        # 像素格式
        if not codec.endswith('videotoolbox'):
            command.extend(['-pix_fmt', 'yuv420p'])
            
        # HEVC/H.265 需要添加 tag 才能被 QuickTime 和 Finder 识别
        if codec in ['libx265', 'hevc_videotoolbox']:
            command.extend(['-tag:v', 'hvc1'])

        # 线程数（非硬件加速时使用）
        if not self.scheme.get('use_hardware'):
            command.extend(['-threads', str(self.cpu_cores)])

        command.append(output_video_path)
        return command

    def run(self):
        if not os.path.exists(self.target_folder):
            os.makedirs(self.target_folder)

        video_extensions = ['.mp4', '.avi', '.mov', '.mkv']
        
        # 查找第一个选中的文件（不是文件夹）
        def find_first_selected_file():
            """查找第一个选中的文件项目"""
            
            def scan_item(item):
                if item.checkState(0) != Qt.CheckState.Unchecked:
                    # 跳过正在取消勾选的项目
                    file_path = item.data(0, Qt.ItemDataRole.UserRole)
                    if file_path in self._pending_uncheck_items:
                        return None
                    # 如果是文件（没有子节点）
                    if item.childCount() == 0:
                        if file_path and os.path.splitext(file_path)[1].lower() in video_extensions:
                            return (file_path, item)
                    # 如果是文件夹，递归查找
                    for i in range(item.childCount()):
                        result = scan_item(item.child(i))
                        if result:
                            return result
                return None
            
            iterator = QTreeWidgetItemIterator(self.tree)
            while iterator.value():
                item = iterator.value()
                if item.parent() is None:
                    result = scan_item(item)
                    if result:
                        return result
                iterator += 1
            return None, None

        # 循环处理选中的文件
        while self.is_running:
            # 每次循环都从 UI 读取最新配置
            window = self.parent()
            if window:
                self.cpu_cores = window.cpu_spin.value()
                self.scheme_id, self.scheme = window.get_current_scheme()
                self.delete_source = window.replace_source_cb.isChecked()
            
            # 每次都获取第一个选中的文件
            file_path, item = find_first_selected_file()
            
            if not file_path:
                # 没有待处理的文件，退出循环
                break
            
            # 获取相对路径
            rel_path = os.path.relpath(os.path.dirname(file_path), self.folder_path)
            
            try:
                # 检查文件是否存在
                if not os.path.exists(file_path):
                    print(f"文件不存在：{file_path}")
                    error_info = {
                        "file_name": os.path.basename(file_path),
                        "status": "文件不存在",
                        "error": True,
                        "compression_time": datetime.datetime.now().isoformat()
                    }
                    window = self.parent()
                    if window:
                        window.save_compression_history(file_path, error_info)
                    self.progress_signal.emit(error_info)
                    # 添加到待取消列表，避免重复处理
                    self._pending_uncheck_items.add(file_path)
                    self.uncheck_item_signal.emit(file_path)
                    continue

                try:
                    file = os.path.basename(file_path)
                    input_video_path = file_path
                    
                    # 定义输出文件路径，保持原有目录结构
                    file_name_without_extension = os.path.splitext(file)[0]
                    file_extension = os.path.splitext(file)[1]
                    output_video_name = file_name_without_extension + "_comp" + file_extension
                    
                    # 创建目标子文件夹（如果不存在）
                    target_subfolder = os.path.join(self.target_folder, rel_path) if rel_path != '.' else self.target_folder
                    if not os.path.exists(target_subfolder):
                        os.makedirs(target_subfolder)
                    
                    output_video_path = os.path.join(target_subfolder, output_video_name)
                    
                    # 获取原始文件大小
                    input_video_size = os.path.getsize(input_video_path)
                    start_time = time.time()
                    print(f"正在压缩：{input_video_path}，原文件大小：{input_video_size / 1024 / 1024:.2f}MB")
                    
                    # 获取视频信息并更新表格
                    appropriate_bitrate, duration, current_bitrate, frame_rate = estimate_appropriate_bitrate(input_video_path, self.quantization_coef)
                    if appropriate_bitrate == 0:
                        print(f"无法获取视频信息，跳过压缩：{input_video_path}")
                        self.progress_signal.emit({
                            "file_name": file,
                            "status": "获取信息失败",
                            "error": True
                        })
                        # 添加到待取消列表，避免重复处理
                        self._pending_uncheck_items.add(file_path)
                        self.uncheck_item_signal.emit(file_path)
                        continue

                    # 检查是否需要压缩
                    # 0.95 是比较合适的，但是 0.94 这种压缩后可能比例也就小 1%，不如多算一点
                    if current_bitrate and appropriate_bitrate >= current_bitrate * 0.9:
                        print(f"无需压缩：{file}，新比特率（{appropriate_bitrate/1024/1024:.2f}Mbps）接近或高于原比特率（{current_bitrate/1024/1024:.2f}Mbps）")
                        
                        # 检查是否已有比特率数据
                        has_existing_data = False
                        if item and item.text(4).strip():  # 检查原始比特率列是否有内容
                            has_existing_data = True
                        
                        if not has_existing_data:
                            progress_data = {
                                "file_name": file,
                                "file_path": file_path,
                                "duration": f"{duration:.2f} 秒" if duration and duration != "未知" else "未知",  # 添加"秒"单位
                                "original_size": input_video_size,
                                "original_bitrate": current_bitrate / 1024 / 1024 if current_bitrate else 0,
                                "target_bitrate": appropriate_bitrate / 1024 / 1024,
                                "status": "无需压缩",
                                "skip_compression": True,
                                "compression_time": datetime.datetime.now().isoformat()
                            }
                            
                            # 保存压缩历史
                            window = self.parent()
                            if window:
                                window.save_compression_history(file_path, progress_data)
                            
                            # 发送进度信号
                            self.progress_signal.emit(progress_data)
                        else:
                            # 如果已有数据，只更新状态
                            progress_data = {
                                "file_name": file,
                                "file_path": file_path,
                                "status": "无需压缩",
                                "skip_compression": True
                            }
                            self.progress_signal.emit(progress_data)
                        
                        # 添加到待取消列表，避免重复处理
                        self._pending_uncheck_items.add(file_path)
                        # 取消勾选
                        self.uncheck_item_signal.emit(file_path)
                        continue

                    # 发送开始压缩信号，更新视频信息
                    progress_data = {
                        "file_name": file,
                        "file_path": file_path,  # 添加完整文件路径
                        "duration": f"{duration:.2f} 秒" if duration and duration != "未知" else "未知",  # 添加"秒"单位
                        "original_size": input_video_size,
                        "original_bitrate": current_bitrate / 1024 / 1024 if current_bitrate else 0,
                        "target_bitrate": appropriate_bitrate / 1024 / 1024,
                        "status": "正在压缩"
                    }
                    self.progress_signal.emit(progress_data)

                    # 直接压缩为目标文件
                    try:
                        # 使用当前方案的命令构建方法
                        command = self.build_ffmpeg_command(input_video_path, output_video_path, appropriate_bitrate)
                        print(f"使用压缩方案: {self.scheme.get('name', '未知')}")
                        creation_flags = subprocess.CREATE_NO_WINDOW if platform.system() == 'Windows' else 0
                        self.current_process = subprocess.Popen(
                            command,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL,
                            universal_newlines=True,
                            creationflags=creation_flags,
                            bufsize=1
                        )

                        # 读取进度信息
                        last_progress_time = time.time()
                        while self.current_process.poll() is None and self.is_running:
                            # 使用select来实现非阻塞读取
                            if platform.system() != 'Windows':
                                import select
                                reads, _, _ = select.select([self.current_process.stdout], [], [], 0.1)
                                if not reads:
                                    # 检查是否超过60秒没有进度更新
                                    if time.time() - last_progress_time > 60:
                                        print("压缩进程可能已经卡住，正在终止...")
                                        self.current_process.terminate()
                                        break
                                    continue
                            
                            line = self.current_process.stdout.readline()
                            if not line and self.current_process.poll() is not None:
                                break
                            
                            if line:
                                last_progress_time = time.time()
                                if 'out_time_ms=' in line:
                                    try:
                                        # 处理 'N/A' 的情况
                                        time_str = line.split('=')[1].strip()
                                        if time_str != 'N/A':
                                            time_ms = int(time_str) / 1000000  # 转换为秒
                                            if duration:
                                                progress = (time_ms / float(duration)) * 100
                                                # 更新进度信息
                                                progress_data.update({
                                                    "status": f"正在压缩 {progress:.1f}%"
                                                })
                                                self.progress_signal.emit(progress_data)
                                    except (ValueError, IndexError) as e:
                                        print(f"解析进度信息失败：{e}")
                                        continue

                        # 检查进程是否正常结束
                        return_code = self.current_process.poll()
                        if return_code is None:
                            self.current_process.terminate()
                            print("压缩进程被终止")
                            self._pending_uncheck_items.add(file_path)
                            self.uncheck_item_signal.emit(file_path)
                            return
                        elif return_code != 0:
                            stderr_output = self.current_process.stderr.read()
                            print(f"压缩失败，错误码：{return_code}，错误信息：{stderr_output}")
                            progress_data.update({"status": "压缩失败"})
                            self.progress_signal.emit(progress_data)
                            self._pending_uncheck_items.add(file_path)
                            self.uncheck_item_signal.emit(file_path)
                            return

                        if not self.is_running:
                            if os.path.exists(output_video_path):
                                os.remove(output_video_path)
                            return

                        # 检查压缩结果
                        if os.path.exists(output_video_path):
                            output_video_size = os.path.getsize(output_video_path)
                            end_time = time.time()
                            
                            # 更新状态为"计算SSIM中"
                            progress_data.update({
                                "compressed_size": output_video_size,
                                "compression_ratio": output_video_size / input_video_size,
                                "time_taken": end_time - start_time,
                                "status": "计算SSIM中"
                            })
                            self.progress_signal.emit(progress_data)
                            
                            # 计算SSIM并获取带数值的影响程度描述
                            ssim = self.calculate_ssim(input_video_path, output_video_path)
                            impact_level = self.get_impact_level(ssim)

                            # 保存压缩信息
                            window = self.parent()
                            if window:
                                compression_info = {
                                    "file_name": os.path.basename(file_path),
                                    "duration": progress_data.get("duration"),
                                    "original_size": input_video_size,
                                    "original_bitrate": current_bitrate / 1024 / 1024 if current_bitrate else 0,
                                    "target_bitrate": appropriate_bitrate / 1024 / 1024,
                                    "compressed_size": output_video_size,
                                    "compression_ratio": output_video_size / input_video_size,
                                    "impact_level": impact_level,
                                    "status": "完成",
                                    "compression_time": datetime.datetime.now().isoformat()
                                }
                                window.save_compression_history(file_path, compression_info)
                            
                            # 更新状态为"复制属性中"
                            progress_data.update({
                                "status": "复制属性中"
                            })
                            self.progress_signal.emit(progress_data)
                            
                            # 复制文件属性
                            if self.copy_video_metadata(input_video_path, output_video_path):
                                # 如果启用了替换源文件选项
                                if self.delete_source:  # 保持变量名不变，但功能改为替换
                                    try:
                                        # 备份原文件（添加.bak后缀）
                                        backup_path = input_video_path + '.bak'
                                        os.rename(input_video_path, backup_path)
                                        
                                        # 将压缩后的文件移动到源文件位置
                                        os.rename(output_video_path, input_video_path)
                                        
                                        # 删除备份文件
                                        os.remove(backup_path)
                                        
                                        print(f"已替换源文件：{input_video_path}")
                                    except Exception as e:
                                        print(f"替换源文件失败：{e}")
                                        # 如果替换失败，尝试恢复原文件
                                        try:
                                            if os.path.exists(backup_path):
                                                os.rename(backup_path, input_video_path)
                                        except Exception as e2:
                                            print(f"恢复原文件失败：{e2}")
                                
                                # 更新最终结果
                                progress_data.update({
                                    "impact_level": impact_level,
                                    "status": "完成"
                                })
                            else:
                                progress_data.update({
                                    "impact_level": impact_level,
                                    "status": "完成(属性复制失败)"
                                })
                            self.progress_signal.emit(progress_data)
                            # 添加到待取消列表，避免重复处理
                            self._pending_uncheck_items.add(file_path)
                            self.uncheck_item_signal.emit(file_path)
                        else:
                            print(f"压缩失败：{file}")
                            progress_data.update({
                                "status": "压缩失败",
                                "impact_level": "未知"
                            })
                            self.progress_signal.emit(progress_data)
                            # 添加到待取消列表，避免重复处理
                            self._pending_uncheck_items.add(file_path)
                            self.uncheck_item_signal.emit(file_path)

                    except Exception as e:
                        print(f"压缩视频失败：{e}")
                        progress_data.update({"status": "压缩失败"})
                        self.progress_signal.emit(progress_data)

                except Exception as e:
                    print(f"压缩视频失败：{e}")
                    error_info = {
                        "file_name": os.path.basename(file_path),
                        "status": f"压缩失败：{str(e)}",
                        "error": True,
                        "compression_time": datetime.datetime.now().isoformat()
                    }
                    window = self.parent()
                    if window:
                        window.save_compression_history(file_path, error_info)
                    self.progress_signal.emit(error_info)
                    # 添加到待取消列表，避免重复处理
                    self._pending_uncheck_items.add(file_path)
                    self.uncheck_item_signal.emit(file_path)
                    continue

            except Exception as e:
                print(f"处理文件失败：{e}")
                error_info = {
                    "file_name": os.path.basename(file_path),
                    "status": f"处理失败：{str(e)}",
                    "error": True,
                    "compression_time": datetime.datetime.now().isoformat()
                }
                # 立即保存错误信息
                window = self.parent()
                if window:
                    window.save_compression_history(file_path, error_info)
                else:
                    print(f"无法保存错误信息：window is None")
                
                self.progress_signal.emit(error_info)
                # 添加到待取消列表，避免重复处理
                self._pending_uncheck_items.add(file_path)
                item.setCheckState(0, Qt.CheckState.Unchecked)
                continue

        self.finished_signal.emit()

    def stop(self):
        self.is_running = False
        # 如果有正在运行的进程，立即终止它
        if self.current_process:
            try:
                if platform.system() == 'Windows':
                    import ctypes
                    PROCESS_TERMINATE = 1
                    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, self.current_process.pid)
                    ctypes.windll.kernel32.TerminateProcess(handle, -1)
                    ctypes.windll.kernel32.CloseHandle(handle)
                else:
                    import signal
                    os.kill(self.current_process.pid, signal.SIGTERM)
            except Exception as e:
                print(f"终止进程失败：{e}")

    def calculate_ssim(self, original_path, compressed_path):
        """计算两个视频的SSIM值"""
        try:
            # 使用ffmpeg提取一帧进行比较
            command = [
                'ffmpeg',
                '-i', original_path,
                '-i', compressed_path,
                '-filter_complex', '[0:v][1:v]ssim',
                '-f', 'null',
                '-'
            ]
            result = subprocess.run(command, capture_output=True, text=True)
            
            # 从输出中提取SSIM值
            for line in result.stderr.split('\n'):
                if 'SSIM' in line:
                    try:
                        ssim = float(line.split('All:')[1].split('(')[0].strip())
                        return ssim
                    except:
                        return None
            return None
        except Exception as e:
            print(f"计算SSIM失败：{e}")
            return None

    def get_impact_level(self, ssim):
        """根据SSIM值返回影响程度描述和具体数值"""
        if ssim is None:
            return "未知"
        
        # 格式化SSIM值为百分比
        ssim_percent = f"{ssim * 100:.2f}%"
        
        if ssim >= 0.98:
            return f"极小 ({ssim_percent})"
        elif ssim >= 0.95:
            return f"轻微 ({ssim_percent})"
        elif ssim >= 0.90:
            return f"中等 ({ssim_percent})"
        else:
            return f"显著 ({ssim_percent})"

    def copy_video_metadata(self, input_path, output_path):
        """复制视频的所有元数据信息，包括拍摄设备、相机镜头等所有元数据"""
        try:
            # 保存原始文件的修改时间
            original_mtime = os.path.getmtime(input_path)
            
            # 先获取原始文件的所有元数据
            probe_command = [
                'ffprobe',
                '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                '-show_streams',
                input_path
            ]
            
            probe_result = subprocess.run(probe_command, capture_output=True, text=True)
            metadata = {}
            if probe_result.returncode == 0:
                try:
                    probe_data = json.loads(probe_result.stdout)
                    # 收集格式元数据
                    if 'format' in probe_data and 'tags' in probe_data['format']:
                        metadata.update(probe_data['format']['tags'])
                    # 收集流元数据
                    if 'streams' in probe_data:
                        for stream in probe_data['streams']:
                            if 'tags' in stream:
                                metadata.update(stream['tags'])
                except json.JSONDecodeError:
                    print("解析元数据失败")

            # 构建元数据参数
            metadata_args = []
            for key, value in metadata.items():
                # 处理特殊字符
                value = value.replace('"', '\\"')
                metadata_args.extend(['-metadata', f'{key}={value}'])

            # 使用ffmpeg复制所有元数据和流信息
            command = [
                'ffmpeg', 
                '-i', input_path,  # 输入原始文件
                '-i', output_path,  # 压缩后的文件
                '-map', '1:v',  # 使用压缩后的视频流
                '-map', '1:a?',  # 使用压缩后的音频流（如果存在）
                '-map_metadata', '0',  # 复制全局元数据
                '-map_metadata:s', '0',  # 复制流元数据
                '-c', 'copy'  # 仅复制，不重新编码
            ]
            
            # 添加所有收集到的元数据
            command.extend(metadata_args)
            
            # 添加其他必要参数
            command.extend([
                '-movflags', '+faststart',  # 优化文件结构
                '-ignore_editlist', '1',  # 忽略编辑列表
                '-y',  # 自动覆盖
                f"{os.path.splitext(output_path)[0]}_temp{os.path.splitext(output_path)[1]}"
            ])
            
            # 执行命令
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0:
                print(f"ffmpeg命令执行失败：{result.stderr}")
                # 尝试使用更简单的方式重试
                return self.simple_copy_metadata(input_path, output_path)
            
            # 在替换文件之前，检查修改时间
            try:
                temp_path = f"{os.path.splitext(output_path)[0]}_temp{os.path.splitext(output_path)[1]}"
                
                # 复制文件时间属性和其他文件系统属性到临时文件
                shutil.copystat(input_path, temp_path)
                
                # 检查临时文件的修改时间
                temp_mtime = os.path.getmtime(temp_path)
                
                # 比较修改时间，允许1秒的误差
                if abs(original_mtime - temp_mtime) > 1:
                    print(f"警告：文件修改时间不一致！")
                    print(f"原始文件：{time.ctime(original_mtime)}")
                    print(f"临时文件：{time.ctime(temp_mtime)}")
                    print("取消覆盖操作")
                    return False
                
                # 修改时间一致，继续替换操作
                if platform.system() == 'Windows' and os.path.exists(output_path):
                    os.remove(output_path)
                
                os.rename(temp_path, output_path)
                
                # 再次检查最终文件的修改时间
                final_mtime = os.path.getmtime(output_path)
                
                if abs(original_mtime - final_mtime) > 1:
                    print(f"警告：最终文件修改时间不一致！")
                    print(f"原始文件：{time.ctime(original_mtime)}")
                    print(f"最终文件：{time.ctime(final_mtime)}")
                    # 尝试再次修正时间
                    os.utime(output_path, (os.path.getatime(input_path), original_mtime))
                    
                    # 最后检查一次
                    final_check_mtime = os.path.getmtime(output_path)
                    if abs(original_mtime - final_check_mtime) > 1:
                        print("无法修正文件时间，操作失败")
                        return False
                    else:
                        print("文件时间已修正")
                
                print("\n元数据复制完成，文件时间一致")
                return True
                
            except Exception as e:
                print(f"\n替换文件失败：{e}")
                return False
                
        except Exception as e:
            print(f"\n复制元数据失败：{e}")
            return self.simple_copy_metadata(input_path, output_path)
        finally:
            # 清理可能存在的临时文件
            try:
                temp_path = f"{os.path.splitext(output_path)[0]}_temp{os.path.splitext(output_path)[1]}"
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception as e:
                print(f"\n清理临时文件失败：{e}")

    def simple_copy_metadata(self, input_path, output_path):
        """使用更简单的方式复制元数据（作为备选方案）"""
        try:
            # 保存原始文件的修改时间
            original_mtime = os.path.getmtime(input_path)
            
            # 获取原始文件的所有元数据
            probe_command = [
                'ffprobe',
                '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                '-show_streams',
                input_path
            ]
            
            probe_result = subprocess.run(probe_command, capture_output=True, text=True)
            metadata = {}
            if probe_result.returncode == 0:
                try:
                    probe_data = json.loads(probe_result.stdout)
                    if 'format' in probe_data and 'tags' in probe_data['format']:
                        metadata.update(probe_data['format']['tags'])
                    if 'streams' in probe_data:
                        for stream in probe_data['streams']:
                            if 'tags' in stream:
                                metadata.update(stream['tags'])
                except json.JSONDecodeError:
                    print("解析元数据失败")

            # 构建元数据参数
            metadata_args = []
            for key, value in metadata.items():
                value = value.replace('"', '\\"')
                metadata_args.extend(['-metadata', f'{key}={value}'])

            command = [
                'ffmpeg',
                '-i', input_path,
                '-i', output_path,
                '-map', '1',  # 使用第二个输入的所有流
                '-map_metadata', '0'  # 复制全局元数据
            ]
            
            # 添加所有收集到的元数据
            command.extend(metadata_args)
            
            # 添加其他必要参数
            command.extend([
                '-c', 'copy',
                '-movflags', '+faststart',
                '-ignore_editlist', '1',
                '-y',
                f"{os.path.splitext(output_path)[0]}_temp{os.path.splitext(output_path)[1]}"
            ])
            
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode == 0:
                temp_path = f"{os.path.splitext(output_path)[0]}_temp{os.path.splitext(output_path)[1]}"
                if platform.system() == 'Windows' and os.path.exists(output_path):
                    os.remove(output_path)
                os.rename(temp_path, output_path)
                shutil.copystat(input_path, output_path)
                
                # 检查临时文件的修改时间
                temp_mtime = os.path.getmtime(temp_path)
                if abs(original_mtime - temp_mtime) > 1:
                    print(f"警告：文件修改时间不一致！")
                    print(f"原始文件：{time.ctime(original_mtime)}")
                    print(f"临时文件：{time.ctime(temp_mtime)}")
                    print("取消覆盖操作")
                    return False
                
                # 继续替换操作
                if platform.system() == 'Windows' and os.path.exists(output_path):
                    os.remove(output_path)
                os.rename(temp_path, output_path)
                
                # 检查最终文件的修改时间
                final_mtime = os.path.getmtime(output_path)
                if abs(original_mtime - final_mtime) > 1:
                    print(f"警告：最终文件修改时间不一致！")
                    print(f"原始文件：{time.ctime(original_mtime)}")
                    print(f"最终文件：{time.ctime(final_mtime)}")
                    # 尝试修正时间
                    os.utime(output_path, (os.path.getatime(input_path), original_mtime))
                    
                    # 最后检查
                    if abs(original_mtime - os.path.getmtime(output_path)) > 1:
                        print("无法修正文件时间，操作失败")
                        return False
                    print("文件时间已修正")
                
                return True
                
            return False
        except Exception as e:
            print(f"简单复制元数据失败：{e}")
            return False


class ThumbnailLoader(QThread):
    thumbnail_ready = pyqtSignal(object, QPixmap)
    
    def __init__(self, file_path, item):
        super().__init__()
        self.file_path = file_path
        self.item = item
        
    def run(self):
        try:
            command = [
                'ffmpeg',
                '-i', self.file_path,
                '-vf', 'scale=120:-1',
                '-frames:v', '1',
                '-f', 'image2pipe',
                '-vcodec', 'png',
                '-'
            ]
            
            result = subprocess.run(command, capture_output=True)
            if result.returncode == 0:
                image_data = QByteArray(result.stdout)
                pixmap = QPixmap()
                if pixmap.loadFromData(image_data):
                    if pixmap.height() > 67:
                        pixmap = pixmap.scaledToHeight(67, Qt.TransformationMode.SmoothTransformation)
                    self.thumbnail_ready.emit(self.item, pixmap)
        except Exception as e:
            print(f"生成缩略图失败：{e}")

class VideoInfoWorker(QThread):
    """异步获取视频信息的工作线程"""
    info_ready = pyqtSignal(str)
    
    def __init__(self, file_path):
        super().__init__()
        self.file_path = file_path
        
    def run(self):
        try:
            # 获取文件大小
            file_size = os.path.getsize(self.file_path)
            size_str = self.format_size(file_size)
            
            command = [
                'ffprobe',
                '-v', 'error',
                '-select_streams', 'v:0',
                '-show_entries', 'stream=width,height,r_frame_rate,duration,bit_rate',
                '-of', 'json',
                self.file_path
            ]
            
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode == 0:
                info = json.loads(result.stdout)
                if 'streams' in info and info['streams']:
                    stream = info['streams'][0]
                    
                    # 获取分辨率
                    width = stream.get('width', 'N/A')
                    height = stream.get('height', 'N/A')
                    resolution = f"{width}x{height}" if width != 'N/A' else 'N/A'
                    
                    # 获取帧率
                    fps = 'N/A'
                    if 'r_frame_rate' in stream:
                        try:
                            num, den = map(int, stream['r_frame_rate'].split('/'))
                            fps = f"{num/den:.2f}"
                        except:
                            pass
                    
                    # 获取时长
                    duration = 'N/A'
                    if 'duration' in stream:
                        try:
                            duration = f"{float(stream['duration']):.2f}"
                        except:
                            pass
                            
                    # 获取比特率
                    bitrate = 'N/A'
                    if 'bit_rate' in stream:
                        try:
                            bitrate = f"{int(stream['bit_rate'])/1024/1024:.2f}"
                        except:
                            pass
                    
                    # 生成信息文本
                    info_text = f"分辨率: {resolution} | 帧率: {fps} fps | 时长: {duration}s | 大小: {size_str} | 比特率: {bitrate} Mbps"
                    self.info_ready.emit(info_text)
                else:
                    self.info_ready.emit("无法获取视频信息")
        except Exception as e:
            print(f"获取视频信息失败：{e}")
            self.info_ready.emit("获取视频信息失败")
    
    def format_size(self, size):
        """格式化文件大小显示"""
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024.0:
                return f"{size:.2f} {unit}"
            size /= 1024.0
        return f"{size:.2f} PB"

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # 初始化数据库
        self.init_database()

        self.setWindowTitle("视频批量压缩工具")
        self.setMinimumSize(800, 600)

        # 加载窗口设置
        self.settings_file = "settings.json"
        self.load_window_settings()

        # 主布局
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        layout = QVBoxLayout(main_widget)

        # 文件夹选择区域
        folder_layout = QHBoxLayout()
        self.source_path_label = QLabel("源文件夹：")
        self.source_path_button = QPushButton("选择")  # 改为更短的按钮文字
        self.source_path_button.setFixedWidth(60)  # 设置固定宽度
        self.source_path_button.clicked.connect(self.select_source_folder)
        folder_layout.addWidget(self.source_path_label)
        folder_layout.addWidget(self.source_path_button)
        folder_layout.addStretch()  # 添加弹性空间
        layout.addLayout(folder_layout)

        # 将量化系数和CPU核心数放在同一行
        params_layout = QHBoxLayout()

        # 压缩方案选择
        scheme_label = QLabel("压缩方案:")
        self.scheme_combo = QComboBox()
        self.scheme_combo.setFixedWidth(140)
        self.scheme_combo.currentTextChanged.connect(self.on_scheme_changed)

        params_layout.addWidget(scheme_label)
        params_layout.addWidget(self.scheme_combo)

        # 添加一些间距
        params_layout.addSpacing(10)

        # 量化系数设置
        coef_label = QLabel("量化系数:")
        self.coef_spin = QDoubleSpinBox()
        self.coef_spin.setRange(0.01, 1.00)
        self.coef_spin.setSingleStep(0.01)
        self.coef_spin.setDecimals(2)
        self.coef_spin.setValue(0.12)
        self.coef_spin.setToolTip(
            "<b>量化系数（Quantization Parameter）</b><br>"
            "<hr>"
            "<b>作用：</b>控制视频压缩时的画质损失程度<br><br>"
            "<b>数值变化的影响：</b><br>"
            "&nbsp;&nbsp;• 值越小 → 画质越好、文件越大、速度越慢<br>"
            "&nbsp;&nbsp;• 值越大 → 画质越差、文件越小、速度越快<br><br>"
            "<b>推荐档位：</b><br>"
            "&nbsp;&nbsp;• <b>0.07-0.10</b>：高质量，画质损失极小，文件较大<br>"
            "&nbsp;&nbsp;• <b>0.10-0.13</b>：均衡画质，推荐日常使用<br>"
            "&nbsp;&nbsp;• <b>0.13-0.18</b>：轻度压缩，画质可接受<br>"
            "&nbsp;&nbsp;• <b>0.18-0.25</b>：高压缩，画质明显下降<br><br>"
            "<b>计算原理：</b><br>"
            "量化系数用于估算目标比特率：<br>"
            "目标比特率 = 宽 × 高 × 帧率 × 量化系数<br><br>"
            "<b>说明：</b>该参数仅在 CRF 模式下生效，"
            "硬件加速方案会自动使用内置的质量参数。"
        )
        self.coef_spin.valueChanged.connect(self.on_coef_changed)

        # 添加警告提示
        self.coef_warning = QLabel("")
        self.coef_warning.setStyleSheet("color: red")

        params_layout.addWidget(coef_label)
        params_layout.addWidget(self.coef_spin)
        params_layout.addWidget(self.coef_warning)

        # 添加一些间距
        params_layout.addSpacing(10)

        # CPU核心数设置
        cpu_label = QLabel("CPU核心数:")
        self.cpu_spin = QSpinBox()
        self.cpu_spin.setMinimum(1)
        self.cpu_spin.setMaximum(multiprocessing.cpu_count())
        self.cpu_spin.setValue(max(1, multiprocessing.cpu_count() // 2))
        self.cpu_spin.valueChanged.connect(self.on_cpu_changed)
        params_layout.addWidget(cpu_label)
        params_layout.addWidget(self.cpu_spin)

        # 方案说明标签
        self.scheme_description = QLabel("")
        self.scheme_description.setStyleSheet("color: #666; font-size: 11px")

        params_layout.addStretch()  # 添加弹性空间
        layout.addLayout(params_layout)

        # 方案说明显示区域
        layout.addWidget(self.scheme_description)

        # 初始化压缩方案（UI创建之后）
        self.init_compression_schemes()

        # 先定义所有需要的方法
        self.init_methods()

        # 将表格改为树形结构
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['文件'])
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        # 启用复选框
        self.tree.setColumnCount(1)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        # 添加这一行来启用复选框
        self.tree.setItemsExpandable(True)
        self.tree.setAlternatingRowColors(True)
        
        # 设置缩略图列的宽度和行高
        self.tree.setColumnWidth(1, 120)  # 设置缩略图列宽（改为第二列）
        self.tree.setIconSize(QSize(120, 67))
        
        # 其他列自适应内容
        for i in range(2, self.tree.columnCount()):  # 从第三列开始自适应
            self.tree.header().setSectionResizeMode(
                i, QHeaderView.ResizeMode.ResizeToContents
            )
        
        # 第一列（文件夹/文件名）可以伸展
        self.tree.header().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Interactive
        )
        self.tree.setColumnWidth(0, 200)  # 设置默认宽度
        
        # 设置为只读
        self.tree.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)
        self.tree.itemDoubleClicked.connect(self.handle_item_double_click)
        layout.addWidget(self.tree)
        
        # 存储缩略图加载线程的引用
        self.thumbnail_threads = []

        # 展开/折叠按钮和选项的布局
        options_layout = QHBoxLayout()
        
        # 展开/折叠按钮
        self.expand_button = QPushButton("展开全部")
        self.expand_button.clicked.connect(self.toggle_expand_collapse)
        self.expand_button.setFixedWidth(100)
        options_layout.addWidget(self.expand_button)
        
        # 添加全选按钮
        self.select_all_button = QPushButton("全选")
        self.select_all_button.clicked.connect(self.select_all_items)
        self.select_all_button.setFixedWidth(60)
        options_layout.addWidget(self.select_all_button)
        
        # 添加取消选择按钮
        self.deselect_all_button = QPushButton("取消")
        self.deselect_all_button.clicked.connect(self.deselect_all_items)
        self.deselect_all_button.setFixedWidth(60)
        options_layout.addWidget(self.deselect_all_button)
        
        # 添加反选按钮
        self.invert_selection_button = QPushButton("反选")
        self.invert_selection_button.clicked.connect(self.invert_selection)
        self.invert_selection_button.setFixedWidth(60)
        options_layout.addWidget(self.invert_selection_button)
        
        # 添加弹性空间
        options_layout.addStretch()
        
        # 显示缩略图选项
        self.show_thumbnail_cb = QCheckBox("显示缩略图")
        self.show_thumbnail_cb.setChecked(True)  # 默认显示
        self.show_thumbnail_cb.stateChanged.connect(self.toggle_thumbnails)
        options_layout.addWidget(self.show_thumbnail_cb)
        
        # 替换源文件选项
        self.replace_source_cb = QCheckBox("压缩后替换源文件")
        self.replace_source_cb.stateChanged.connect(self.on_replace_source_changed)
        options_layout.addWidget(self.replace_source_cb)
        
        # 将选项布局添加到主布局
        layout.addLayout(options_layout)

        # 控制按钮
        button_layout = QHBoxLayout()
        self.start_button = QPushButton("开始压缩")
        self.stop_button = QPushButton("停止压缩")
        self.start_button.clicked.connect(self.start_compression)
        self.stop_button.clicked.connect(self.stop_compression)
        self.stop_button.setEnabled(False)
        button_layout.addWidget(self.start_button)
        button_layout.addWidget(self.stop_button)
        layout.addLayout(button_layout)

        # 最后再加载设置
        self.load_settings()

        self.temp_files = []  # 用于跟踪临时文件

        # 设置树形控件接收键盘事件
        self.tree.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # 连接键盘事件处理函数
        self.tree.keyPressEvent = self.tree_key_press_event

        # 添加状态栏
        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)
        
        # 创建状态栏的标签
        self.video_info_label = QLabel()
        self.processing_label = QLabel()  # 新增：处理进度标签
        self.selection_info_label = QLabel()
        
        # 添加标签到状态栏
        self.statusBar.addWidget(self.video_info_label, 1)  # 设置拉伸因子为1
        self.statusBar.addWidget(self.processing_label, 2)  # 设置拉伸因子为2，使其占据更多空间
        self.statusBar.addPermanentWidget(self.selection_info_label)
        
        # 连接树形控件的选择变化信号
        self.tree.itemSelectionChanged.connect(self.update_status_bar)
        self.tree.itemChanged.connect(self.update_selection_count)

        # 用于存储当前的视频信息工作线程
        self.current_info_worker = None

        # 创建菜单栏
        self.create_menus()

    def init_compression_schemes(self):
        """初始化压缩方案选择器"""
        self.all_schemes = get_all_compression_schemes()
        # 阻塞所有初始化过程中的信号
        self.scheme_combo.blockSignals(True)
        self.scheme_combo.currentTextChanged.disconnect(self.on_scheme_changed)
        self.scheme_combo.clear()

        for scheme_id, scheme in self.all_schemes.items():
            display_text = f"{scheme['name']} - {scheme['description']}"
            self.scheme_combo.addItem(display_text, scheme_id)

        # 恢复连接后再设置
        self.scheme_combo.currentTextChanged.connect(self.on_scheme_changed)
        self.scheme_combo.blockSignals(False)
        
        # 加载保存的设置（不保存，因为只是恢复状态）
        self._loading_scheme = True
        try:
            with open(self.settings_file, 'r', encoding='utf-8') as f:
                settings = json.load(f)
                saved_scheme = settings.get('compression_scheme', 'balanced')
                self._apply_scheme(saved_scheme)
        except (FileNotFoundError, json.JSONDecodeError):
            self._apply_scheme('balanced')
        finally:
            self._loading_scheme = False
    
    def _apply_scheme(self, scheme_id):
        """内部方法：应用压缩方案（不触发保存）"""
        for i in range(self.scheme_combo.count()):
            if self.scheme_combo.itemData(i) == scheme_id:
                self.scheme_combo.setCurrentIndex(i)
                self.update_scheme_description(scheme_id)
                return
        # 没找到则选择第一个
        if self.scheme_combo.count() > 0:
            self.scheme_combo.setCurrentIndex(0)

    def set_compression_scheme(self, scheme_id):
        """设置当前压缩方案"""
        for i in range(self.scheme_combo.count()):
            if self.scheme_combo.itemData(i) == scheme_id:
                self.scheme_combo.blockSignals(True)
                self.scheme_combo.setCurrentIndex(i)
                self.scheme_combo.blockSignals(False)
                self.update_scheme_description(scheme_id)
                return

        # 如果没找到，回退到第一个方案
        if self.scheme_combo.count() > 0:
            self.scheme_combo.setCurrentIndex(0)

    def get_current_scheme(self):
        """获取当前选中的压缩方案"""
        scheme_id = self.scheme_combo.currentData()
        if scheme_id and scheme_id in self.all_schemes:
            return scheme_id, self.all_schemes[scheme_id]
        # 备用返回
        return 'balanced', self.all_schemes.get('balanced', COMPRESSION_SCHEMES['balanced'])

    def update_scheme_description(self, scheme_id):
        """更新方案说明 - 显示详细对比"""
        if scheme_id in self.all_schemes:
            scheme = self.all_schemes[scheme_id]
            
            # 构建详细对比信息
            speed = scheme.get('speed', '★★★☆☆')
            # 优先使用 quality_display（星号评分），否则用 quality（数字或默认）
            quality = scheme.get('quality_display', scheme.get('quality', '★★★★☆'))
            cpu = scheme.get('cpu_usage', '中')
            compression = scheme.get('compression', '50%')
            scene = scheme.get('scene', '')
            
            # 格式化显示
            desc = f"速度:{speed} | 画质:{quality} | CPU:{cpu} | 压缩:{compression}"
            if scene:
                desc += f" | 场景:{scene}"
            
            self.scheme_description.setText(desc)
            
            # 同时更新 tooltip
            tooltip = f"""<b>{scheme['name']}</b><br>
            <b>速度:</b> {speed}<br>
            <b>画质:</b> {quality}<br>
            <b>CPU占用:</b> {cpu}<br>
            <b>压缩率:</b> {compression}<br>
            <b>适用场景:</b> {scene}<br>
            <br><i>{scheme['description']}</i>"""
            self.scheme_combo.setToolTip(tooltip)
            
            # 根据方案类型调整控件状态
            if scheme.get('use_hardware'):
                self.cpu_spin.setEnabled(False)
                self.coef_spin.setEnabled(False)
            else:
                self.cpu_spin.setEnabled(True)
                self.coef_spin.setEnabled(True)

    def on_scheme_changed(self, text):
        """处理方案变化"""
        if getattr(self, '_loading_scheme', False):
            return  # 初始化期间不保存
        scheme_id = self.scheme_combo.currentData()
        if scheme_id:
            self.update_scheme_description(scheme_id)
            self.save_scheme_setting(scheme_id)

    def save_scheme_setting(self, scheme_id):
        """保存方案设置"""
        try:
            settings = {}
            if os.path.exists(self.settings_file):
                with open(self.settings_file, 'r', encoding='utf-8') as f:
                    settings = json.load(f)

            settings['compression_scheme'] = scheme_id

            with open(self.settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"保存方案设置失败：{e}")

    def init_methods(self):
        """初始化所有需要的方法"""
        def save_compression_history(self, file_path, compression_info):
            """保存压缩历史到SQLite数据库"""
            try:
                # 如果是文件不存在或无需压缩的状态，不保存
                if compression_info.get('status') in ["文件不存在", "无需压缩"]:
                    return

                # 在当前线程创建新的数据库连接
                with sqlite3.connect('compression_history.db') as conn:
                    cursor = conn.cursor()
                    
                    # 确保表存在
                    cursor.execute('''CREATE TABLE IF NOT EXISTS compression_history
                        (file_path TEXT PRIMARY KEY,
                        file_name TEXT,
                        duration TEXT,
                        original_size INTEGER,
                        original_bitrate REAL,
                        target_bitrate REAL,
                        compressed_size INTEGER,
                        compression_ratio REAL,
                        impact_level TEXT,
                        status TEXT,
                        compression_time TEXT)''')
                    
                    # 检查是否已存在记录
                    cursor.execute('SELECT status FROM compression_history WHERE file_path = ?', (file_path,))
                    existing_record = cursor.fetchone()
                    
                    # 如果记录存在且状态为"完成"，只在新状态也是"完成"时才更新
                    if existing_record and existing_record[0] == "完成" and compression_info.get('status') != "完成":
                        return

                    # 准备数据
                    data = {
                        'file_path': file_path,
                        'file_name': os.path.basename(file_path),
                        'duration': compression_info.get('duration', ''),
                        'original_size': compression_info.get('original_size', 0),
                        'original_bitrate': compression_info.get('original_bitrate', 0),
                        'target_bitrate': compression_info.get('target_bitrate', 0),
                        'compressed_size': compression_info.get('compressed_size', 0),
                        'compression_ratio': compression_info.get('compression_ratio', 0),
                        'impact_level': compression_info.get('impact_level', ''),
                        'status': compression_info.get('status', ''),
                        'compression_time': datetime.datetime.now().isoformat()
                    }

                    # 清理空值和0值
                    data = {k: v for k, v in data.items() if v not in [None, '', 0]}

                    # 构建SQL语句
                    fields = ', '.join(data.keys())
                    placeholders = ', '.join(['?' for _ in data])
                    values = tuple(data.values())

                    # 使用REPLACE语法进行插入或更新
                    sql = f'REPLACE INTO compression_history ({fields}) VALUES ({placeholders})'
                    cursor.execute(sql, values)
                    conn.commit()

            except Exception as e:
                print(f"保存压缩历史失败：{e}")

        def load_compression_history(self):
            """从SQLite数据库加载压缩历史"""
            try:
                # 在当前线程创建新的数据库连接
                with sqlite3.connect('compression_history.db') as conn:
                    cursor = conn.cursor()
                    
                    # 确保表存在
                    cursor.execute('''CREATE TABLE IF NOT EXISTS compression_history
                        (file_path TEXT PRIMARY KEY,
                        file_name TEXT,
                        duration TEXT,
                        original_size INTEGER,
                        original_bitrate REAL,
                        target_bitrate REAL,
                        compressed_size INTEGER,
                        compression_ratio REAL,
                        impact_level TEXT,
                        status TEXT,
                        compression_time TEXT)''')
                    
                    cursor.execute('SELECT * FROM compression_history')
                    rows = cursor.fetchall()
                    
                    # 转换为字典格式
                    history = {}
                    columns = [description[0] for description in cursor.description]
                    
                    for row in rows:
                        record = dict(zip(columns, row))
                        file_path = record.pop('file_path')  # 移除并获取文件路径
                        history[file_path] = record
                    
                    return history
            except Exception as e:
                print(f"加载压缩历史失败：{e}")
                return {}

        # 将方法绑定到实例
        self.save_compression_history = save_compression_history.__get__(self)
        self.load_compression_history = load_compression_history.__get__(self)

    def init_tree_columns(self):
        """初始化树形结构的列"""
        headers = ["文件夹/文件名"]
        headers.extend([
            "时长", "文件大小", "当前比特率",
            "目标比特率", "压缩后大小", "体积比例", "影响程度", "状态"
        ])
        
        self.tree.setColumnCount(len(headers))
        self.tree.setHeaderLabels(headers)
        
        # 设置缩略图列宽度
        if len(headers) > 1 and headers[1] == "缩略图":
            self.tree.setColumnWidth(1, 120)

    def load_settings(self):
        """加载设置"""
        try:
            with open(self.settings_file, 'r', encoding='utf-8') as f:
                settings = json.load(f)
                self.source_folder = settings.get('last_folder', '')
                self.coef_spin.setValue(settings.get('quantization_coef', 0.12))
                self.replace_source_cb.setChecked(settings.get('replace_source', False))
                self.show_thumbnail_cb.setChecked(settings.get('show_thumbnail', True))
                # 加载 CPU 核心数设置
                cpu_cores = settings.get('cpu_cores', max(1, multiprocessing.cpu_count() // 2))
                self.cpu_spin.setValue(cpu_cores)
                if self.source_folder:
                    self.source_path_label.setText(f"源文件夹：{self.source_folder}")
                    self.update_file_list()
        except (FileNotFoundError, json.JSONDecodeError):
            self.source_folder = ''
            self.coef_spin.setValue(0.12)
            self.replace_source_cb.setChecked(False)
            self.show_thumbnail_cb.setChecked(True)
            # 设置默认 CPU 核心数
            self.cpu_spin.setValue(max(1, multiprocessing.cpu_count() // 2))

    def load_window_settings(self):
        """加载窗口设置"""
        try:
            with open(self.settings_file, 'r', encoding='utf-8') as f:
                settings = json.load(f)
                window_settings = settings.get('window', {})
                
                # 获取所有屏幕
                screens = QApplication.screens()
                if not screens:
                    return
                
                # 获取主屏幕尺寸
                primary_screen = QApplication.primaryScreen()
                screen_geometry = primary_screen.availableGeometry()
                
                # 恢复窗口尺寸
                if 'size' in window_settings:
                    width = min(window_settings['size']['width'], screen_geometry.width())
                    height = min(window_settings['size']['height'], screen_geometry.height())
                    self.resize(width, height)
                
                # 恢复窗口位置
                if 'pos' in window_settings:
                    x = window_settings['pos']['x']
                    y = window_settings['pos']['y']
                    
                    # 检查位置是否在任何屏幕内
                    pos_visible = False
                    for screen in screens:
                        screen_geo = screen.availableGeometry()
                        if screen_geo.contains(x, y):
                            pos_visible = True
                            break
                    
                    # 如果位置有效则使用，否则居中显示
                    if pos_visible:
                        self.move(x, y)
                    else:
                        self.center_window()
                else:
                    self.center_window()
                
        except (FileNotFoundError, json.JSONDecodeError):
            self.center_window()

    def center_window(self):
        """将窗口居中显示"""
        screen = QApplication.primaryScreen().availableGeometry()
        size = self.geometry()
        x = (screen.width() - size.width()) // 2
        y = (screen.height() - size.height()) // 2
        self.move(x, y)

    def save_settings(self):
        """保存所有设置"""
        try:
            settings = {}
            if os.path.exists(self.settings_file):
                with open(self.settings_file, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
            
            # 保存树形控件的状态
            tree_state = {
                'expanded': [],  # 展开的节点路径列表
                'checked': [],   # 选中的节点路径列表
                'partially_checked': []  # 部分选中的节点路径列表
            }
            
            def save_item_state(item):
                item_path = item.data(0, Qt.ItemDataRole.UserRole)
                if not item_path:
                    return
                    
                # 保存展开状态
                if item.isExpanded():
                    tree_state['expanded'].append(item_path)
                
                # 保存选中状态
                check_state = item.checkState(0)
                if check_state == Qt.CheckState.Checked:
                    tree_state['checked'].append(item_path)
                elif check_state == Qt.CheckState.PartiallyChecked:
                    tree_state['partially_checked'].append(item_path)
                
                # 递归处理子项目
                for i in range(item.childCount()):
                    save_item_state(item.child(i))
            
            # 遍历所有顶层项目
            for i in range(self.tree.topLevelItemCount()):
                save_item_state(self.tree.topLevelItem(i))
            
            settings.update({
                'last_folder': self.source_folder,
                'quantization_coef': self.coef_spin.value(),
                'replace_source': self.replace_source_cb.isChecked(),
                'show_thumbnail': self.show_thumbnail_cb.isChecked(),
                'tree_state': tree_state,
                'window': {
                    'size': {
                        'width': self.width(),
                        'height': self.height()
                    },
                    'pos': {
                        'x': self.x(),
                        'y': self.y()
                    }
                },
                'cpu_cores': self.cpu_spin.value(),
                'compression_scheme': self.scheme_combo.currentData()  # 保存压缩方案
            })
            
            with open(self.settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"保存设置失败：{e}")

    def save_tree_state(self):
        """单独保存树形控件的状态到tree_state.json"""
        try:
            tree_state = {
                'expanded': [],  # 展开的节点路径列表
                'checked': [],   # 选中的节点路径列表
                'partially_checked': [],  # 部分选中的节点路径列表
                'scroll_position': {  # 添加滚动位置
                    'horizontal': self.tree.horizontalScrollBar().value(),
                    'vertical': self.tree.verticalScrollBar().value()
                }
            }
            
            # 遍历所有项目（包括子项目）
            iterator = QTreeWidgetItemIterator(self.tree)
            while iterator.value():
                item = iterator.value()
                item_path = item.data(0, Qt.ItemDataRole.UserRole)
                if item_path:
                    # 保存展开状态
                    if item.isExpanded():
                        tree_state['expanded'].append(item_path)
                    
                    # 保存选中状态
                    check_state = item.checkState(0)
                    if check_state == Qt.CheckState.Checked:
                        tree_state['checked'].append(item_path)
                    elif check_state == Qt.CheckState.PartiallyChecked:
                        tree_state['partially_checked'].append(item_path)
                
                iterator += 1
            
            # 保存到单独的文件
            with open('tree_state.json', 'w', encoding='utf-8') as f:
                json.dump(tree_state, f, ensure_ascii=False, indent=4)
                print(f"保存树形控件状态：展开 {len(tree_state['expanded'])} 项，"
                      f"选中 {len(tree_state['checked'])} 项，"
                      f"部分选中 {len(tree_state['partially_checked'])} 项，"
                      f"滚动位置 {tree_state['scroll_position']}")
            
        except Exception as e:
            print(f"保存树形控件状态失败：{e}")

    def restore_tree_state(self):
        """从tree_state.json恢复树形控件的状态"""
        try:
            if os.path.exists('tree_state.json'):
                with open('tree_state.json', 'r', encoding='utf-8') as f:
                    tree_state = json.load(f)
                    expanded_paths = set(tree_state.get('expanded', []))
                    checked_paths = set(tree_state.get('checked', []))
                    partially_checked_paths = set(tree_state.get('partially_checked', []))
                    scroll_position = tree_state.get('scroll_position', {'horizontal': 0, 'vertical': 0})
                    
                    print(f"正在恢复树形控件状态：展开 {len(expanded_paths)} 项，"
                          f"选中 {len(checked_paths)} 项，"
                          f"部分选中 {len(partially_checked_paths)} 项，"
                          f"滚动位置 {scroll_position}")
                    
                    # 暂时阻止项目变化信号
                    self.tree.blockSignals(True)
                    
                    # 遍历所有项目（包括子项目）
                    iterator = QTreeWidgetItemIterator(self.tree)
                    while iterator.value():
                        item = iterator.value()
                        item_path = item.data(0, Qt.ItemDataRole.UserRole)
                        
                        if item_path:
                            # 恢复展开状态
                            if item_path in expanded_paths:
                                item.setExpanded(True)
                            
                            # 恢复选中状态
                            if item_path in checked_paths:
                                item.setCheckState(0, Qt.CheckState.Checked)
                            elif item_path in partially_checked_paths:
                                item.setCheckState(0, Qt.CheckState.PartiallyChecked)
                            else:
                                item.setCheckState(0, Qt.CheckState.Unchecked)
                        
                        iterator += 1
                    
                    # 恢复信号
                    self.tree.blockSignals(False)
                    
                    # 恢复滚动位置
                    QTimer.singleShot(100, lambda: self.restore_scroll_position(scroll_position))
                    
                    # 更新展开/折叠按钮的文本
                    any_expanded = False
                    iterator = QTreeWidgetItemIterator(self.tree)
                    while iterator.value():
                        if iterator.value().isExpanded():
                            any_expanded = True
                            break
                        iterator += 1
                    
                    self.expand_button.setText("折叠全部" if any_expanded else "展开全部")
                    
                    # 使用QTimer延迟更新选中数量，确保在UI更新后执行
                    QTimer.singleShot(200, self.update_selection_count)
                    
        except Exception as e:
            print(f"恢复树形控件状态失败：{e}")

    def restore_scroll_position(self, scroll_position):
        """恢复滚动位置"""
        try:
            self.tree.horizontalScrollBar().setValue(scroll_position.get('horizontal', 0))
            self.tree.verticalScrollBar().setValue(scroll_position.get('vertical', 0))
        except Exception as e:
            print(f"恢复滚动位置失败：{e}")

    def select_source_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择源文件夹", self.source_folder)  # 使用上次的路径作为默认值
        if folder:
            self.source_folder = folder
            self.source_path_label.setText(f"源文件夹：{folder}")
            self.save_settings()  # 保存选择的文件夹路径
            self.update_file_list()

    def update_file_list(self):
        video_extensions = ['.mp4', '.avi', '.mov', '.mkv']
        
        # 在更新前禁用树形控件
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        
        # 清理旧的缩略图加载线程
        for thread in self.thumbnail_threads:
            thread.quit()
            thread.wait()
        self.thumbnail_threads.clear()
        
        # 设置列标题
        headers = [
            "文件夹/文件名",
            "缩略图",
            "时长", "文件大小", "当前比特率",
            "目标比特率", "压缩后大小", "体积比例", "影响程度", "状态"
        ]
        
        self.tree.setColumnCount(len(headers))
        self.tree.setHeaderLabels(headers)
        
        # 设置图标大小
        icon_size = QSize(16, 16)  # 设置为16x16像素
        self.tree.setIconSize(icon_size)
        
        # 设置文件名列的默认宽度和其他列的自适应
        self.tree.setColumnWidth(0, 400)  # 设置文件名列宽为400像素
        self.tree.setColumnWidth(1, 120 if self.show_thumbnail_cb.isChecked() else 0)  # 缩略图列
        
        # 其他列自适应内容
        for i in range(2, self.tree.columnCount()):
            self.tree.header().setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        
        # 第一列（文件夹/文件名）可以伸展
        self.tree.header().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Interactive
        )
        
        # 加载压缩历史
        compression_history = self.load_compression_history()
        
        def add_items_recursively(parent_path, parent_item=None):
            items = sorted(os.listdir(parent_path))
            for item_name in items:
                item_path = os.path.join(parent_path, item_name)
                
                # 创建新项目
                if parent_item is None:
                    tree_item = QTreeWidgetItem(self.tree)
                else:
                    tree_item = QTreeWidgetItem(parent_item)
                
                # 设置项目文本和数据
                tree_item.setText(0, item_name)
                tree_item.setData(0, Qt.ItemDataRole.UserRole, item_path)
                
                # 启用复选框
                tree_item.setFlags(tree_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                tree_item.setCheckState(0, Qt.CheckState.Unchecked)
                
                if os.path.isdir(item_path):
                    # 文件夹处理代码...
                    folder_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
                    tree_item.setIcon(0, folder_icon)
                    add_items_recursively(item_path, tree_item)
                else:
                    # 只处理视频文件
                    if os.path.splitext(item_name)[1].lower() in video_extensions:
                        # 设置文件图标
                        file_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
                        tree_item.setIcon(0, file_icon)
                        
                        # 从历史记录中恢复信息
                        if item_path in compression_history:
                            history = compression_history[item_path]
                            # 恢复所有表格字段，确保所有数值都有默认值且不为 None
                            duration = history.get('duration', '')
                            tree_item.setText(2, f"{duration} 秒" if duration else "")  # 时长
                            
                            # 显示原始文件大小
                            original_size = history.get('original_size')
                            if original_size:
                                tree_item.setText(3, format_size(original_size))  # 原始大小
                            
                            # 安全地处理比特率
                            original_bitrate = history.get('original_bitrate')
                            if original_bitrate is not None:
                                tree_item.setText(4, f"{float(original_bitrate):.2f}Mbps")  # 原始比特率
                            else:
                                tree_item.setText(4, "0.00Mbps")
                            
                            target_bitrate = history.get('target_bitrate')
                            if target_bitrate is not None:
                                tree_item.setText(5, f"{float(target_bitrate):.2f}Mbps")  # 目标比特率
                            else:
                                tree_item.setText(5, "0.00Mbps")
                            
                            # 安全地处理压缩后大小
                            compressed_size = history.get('compressed_size')
                            if compressed_size:
                                tree_item.setText(6, format_size(compressed_size))
                            
                            # 安全地处理压缩比例
                            compression_ratio = history.get('compression_ratio')
                            if compression_ratio is not None:
                                tree_item.setText(7, f"{float(compression_ratio)*100:.1f}%")
                            
                            tree_item.setText(8, history.get('impact_level', ''))  # 影响程度
                            tree_item.setText(9, history.get('status', '等待压缩'))  # 状态
                            
                            # 如果压缩已完成，设置文本颜色为灰色
                            if history.get('status') == '完成':
                                for col in range(tree_item.columnCount()):
                                    tree_item.setForeground(col, QColor(128, 128, 128))
                        else:
                            # 新文件，设置初始状态为空
                            tree_item.setText(9, "")  # 修改这里，初始状态为空
                        
                        # 只在开关打开时加载缩略图
                        if self.show_thumbnail_cb.isChecked():
                            thread = ThumbnailLoader(item_path, tree_item)
                            thread.thumbnail_ready.connect(self.set_thumbnail)
                            self.thumbnail_threads.append(thread)
                            thread.start()
                    else:
                        # 移除非视频文件的项目
                        if parent_item:
                            parent_item.removeChild(tree_item)
                        else:
                            index = self.tree.indexOfTopLevelItem(tree_item)
                            self.tree.takeTopLevelItem(index)
        
        # 从源文件夹开始递归添加项目
        if self.source_folder:
            add_items_recursively(self.source_folder)
        
        # 连接项目变化信号
        self.tree.itemChanged.connect(self.on_item_changed)
        
        # 重新启用树形控件的更新
        self.tree.setUpdatesEnabled(True)
        
        # 更新完文件列表后，更新展开/折叠按钮的文本
        for i in range(self.tree.topLevelItemCount()):
            if self.tree.topLevelItem(i).isExpanded():
                self.expand_button.setText("折叠全部")
                break
        else:
            self.expand_button.setText("展开全部")

        # 在文件列表更新完成后恢复状态
        self.restore_tree_state()

    def set_thumbnail(self, item, pixmap):
        """设置缩略图"""
        # 只在显示缩略图开启时设置缩略图
        if self.show_thumbnail_cb.isChecked() and not item.isHidden():
            label = QLabel()
            label.setPixmap(pixmap)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tree.setItemWidget(item, 1, label)

    def start_compression(self):
        if not self.source_folder:
            return
        
        # 重置压缩统计信息
        self.compression_stats = {
            'processed_count': 0,
            'original_total_size': 0,
            'compressed_total_size': 0,
            'current_file': ''
        }
        
        # 更新选中文件的状态为"等待压缩"
        def update_selected_items(item):
            if item.checkState(0) != Qt.CheckState.Unchecked:  # 处理选中和部分选中的项目
                # 如果是文件
                if item.childCount() == 0:
                    file_path = item.data(0, Qt.ItemDataRole.UserRole)
                    if file_path and os.path.splitext(file_path)[1].lower() in ['.mp4', '.avi', '.mov', '.mkv']:
                        item.setText(9, "等待压缩")
                # 如果是文件夹，递归处理选中的子项目
                for i in range(item.childCount()):
                    update_selected_items(item.child(i))
        
        # 从树形控件的根节点开始更新状态
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            if item.parent() is None:  # 只处理顶层项目
                update_selected_items(item)
            iterator += 1
        
        self.source_path_button.setEnabled(False)
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        
        self.compress_thread = VideoCompressThread(
            self.source_folder, 
            self.source_folder, 
            self.replace_source_cb.isChecked(),
            self.coef_spin.value(),
            self.tree
        )
        self.compress_thread.setParent(self)
        self.compress_thread.progress_signal.connect(self.update_progress)
        self.compress_thread.finished_signal.connect(self.compression_finished)
        self.compress_thread.uncheck_item_signal.connect(self.uncheck_tree_item)
        self.compress_thread.start()

    def stop_compression(self):
        if hasattr(self, 'compress_thread'):
            # 立即更新界面状态
            self.source_path_button.setEnabled(True)
            self.start_button.setEnabled(True)
            self.stop_button.setEnabled(False)
            
            # 更新正在压缩的文件状态为"停止压缩"
            iterator = QTreeWidgetItemIterator(self.tree)
            while iterator.value():
                item = iterator.value()
                cell_text = item.text(9)
                if cell_text == "正在压缩" or cell_text.startswith("正在压缩"):  # 匹配"正在压缩"和"正在压缩 XX%"
                    item.setText(9, "停止压缩")
                    current_file = item.data(0, Qt.ItemDataRole.UserRole)  # 这里获取的是完整路径
                    # 如果有临时文件，删除它
                    if current_file:
                        name, ext = os.path.splitext(current_file)
                        temp_file = f"{name}_comp{ext}"
                        try:
                            if os.path.exists(temp_file):
                                os.remove(temp_file)
                                print(f"已删除未完成的临时文件：{temp_file}")
                        except Exception as e:
                            print(f"删除临时文件失败：{e}")
                iterator += 1
            
            # 停止压缩线程
            self.compress_thread.stop()
            self.compress_thread = None

    def update_progress(self, data):
        """更新树形结构中的压缩进度"""
        # 查找对应的项目
        items = []
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            # 使用完整路径而不是仅文件名来匹配
            if item.data(0, Qt.ItemDataRole.UserRole) == data.get("file_path", ""):
                items.append(item)
            iterator += 1

        if not items:
            return
            
        item = items[0]  # 使用找到的第一个匹配项
        file_path = item.data(0, Qt.ItemDataRole.UserRole)  # 获取完整文件路径
        
        # 如果是错误状态，保存错误信息并返回
        if data.get("error"):
            item.setText(9, data["status"])
            self.save_compression_history(file_path, {
                "status": data["status"],
                "error": True,
                "compression_time": datetime.datetime.now().isoformat()
            })
            return

        # 更新各列信息并准备历史记录数据
        history_data = {
            "file_name": os.path.basename(file_path),
            "compression_time": datetime.datetime.now().isoformat()
        }
        
        # 更新并记录各项数据
        if "duration" in data:
            # 处理带有"秒"字的时长字符串
            duration = data['duration']
            if isinstance(duration, str):
                # 如果是字符串，先去掉"秒"字再转换
                duration = duration.replace(" 秒", "")
            
            duration_str = f"{float(duration):.2f}" if duration != "未知" else "未知"
            item.setText(2, f"{duration_str} 秒" if duration_str != "未知" else "未知")
            history_data["duration"] = duration_str
        
        if "original_size" in data:
            item.setText(3, format_size(data["original_size"]))
            history_data["original_size"] = data["original_size"]
        
        if "original_bitrate" in data:
            item.setText(4, f"{data['original_bitrate']:.2f} Mbps")
            history_data["original_bitrate"] = data["original_bitrate"]
        
        if "target_bitrate" in data:
            item.setText(5, f"{data['target_bitrate']:.2f} Mbps")
            history_data["target_bitrate"] = data["target_bitrate"]
        
        # 处理压缩后的信息
        if data.get("skip_compression"):
            # 如果为空，则标记为"-"；否则保留原有数据
            if item.text(6) == "":
                item.setText(6, "-")
            if item.text(7) == "":
                item.setText(7, "-")
            history_data["skip_compression"] = True
        else:
            if "compressed_size" in data:
                compressed_size = data["compressed_size"]
                item.setText(6, format_size(compressed_size))
                history_data["compressed_size"] = compressed_size
                
                if "original_size" in data:
                    ratio = compressed_size / data["original_size"]
                    ratio_text = f"{ratio:.1%}"
                    item.setText(7, ratio_text)
                    history_data["compression_ratio"] = ratio
        
        # 更新影响程度
        if "impact_level" in data:
            item.setText(8, data["impact_level"])
            history_data["impact_level"] = data["impact_level"]
        
        # 更新状态
        item.setText(9, data["status"])
        history_data["status"] = data["status"]
        
        # 当压缩完成时保存历史记录
        if data["status"] in ["完成", "完成(属性复制失败)"]:
            self.save_compression_history(file_path, history_data)
        
        # 更新状态栏中的处理进度
        if data.get("status", "").startswith("正在压缩") or data.get("status") == "计算SSIM中":
            # 获取相对路径
            try:
                rel_path = os.path.relpath(file_path, self.source_folder)
                self.compression_stats['current_file'] = rel_path
                progress_text = data["status"]
                self.processing_label.setText(f"正在处理: {rel_path} | {progress_text}")
            except Exception as e:
                # 如果获取相对路径失败，回退到使用文件名
                file_name = os.path.basename(file_path)
                self.processing_label.setText(f"正在处理: {file_name} | {data['status']}")
        
        # 当一个文件处理完成时，更新统计信息
        if data.get("status") in ["完成", "完成(属性复制失败)"]:
            self.compression_stats['processed_count'] += 1
            if "original_size" in data:
                self.compression_stats['original_total_size'] += data["original_size"]
            if "compressed_size" in data:
                self.compression_stats['compressed_total_size'] += data["compressed_size"]
            
            # 压缩完成，设置文字颜色为灰色
            for col in range(item.columnCount()):
                item.setForeground(col, QColor(128, 128, 128))

    def compression_finished(self):
        """压缩完成后的处理"""
        self.source_path_button.setEnabled(True)
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        
        # 显示最终统计信息
        if self.compression_stats['processed_count'] > 0:
            original_size = format_size(self.compression_stats['original_total_size'])
            compressed_size = format_size(self.compression_stats['compressed_total_size'])
            ratio = (self.compression_stats['compressed_total_size'] / self.compression_stats['original_total_size'] * 100) if self.compression_stats['original_total_size'] > 0 else 0
            
            final_message = f"已压缩 {self.compression_stats['processed_count']} 个视频，{original_size} -> {compressed_size} ({ratio:.1f}%)"
            self.processing_label.setText(final_message)
        else:
            self.processing_label.setText("")
        
        # 重置统计信息
        self.compression_stats = {
            'processed_count': 0,
            'original_total_size': 0,
            'compressed_total_size': 0,
            'current_file': ''
        }

    def uncheck_tree_item(self, file_path):
        """在工作线程中安全地取消勾选树形项目"""
        # 从待取消列表中移除
        if hasattr(self, 'compress_thread') and self.compress_thread:
            self.compress_thread._pending_uncheck_items.discard(file_path)
        
        # 找到对应的 item 并取消勾选
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            if item.data(0, Qt.ItemDataRole.UserRole) == file_path:
                item.setCheckState(0, Qt.CheckState.Unchecked)
                break
            iterator += 1

    def closeEvent(self, event):
        """程序关闭时的处理"""
        # 先停止压缩线程
        if hasattr(self, 'compress_thread') and self.compress_thread is not None:
            self.compress_thread.is_running = False
            if self.compress_thread.current_process:
                self.compress_thread.current_process.terminate()
            self.compress_thread.wait(2000)  # 等待最多2秒
            if self.compress_thread.isRunning():
                self.compress_thread.terminate()
                self.compress_thread.wait(1000)
        
        # 关闭数据库连接
        try:
            if hasattr(self, 'conn'):
                self.conn.close()
        except Exception as e:
            print(f"关闭数据库连接失败：{e}")
            
        # 保存其他设置
        self.save_tree_state()
        self.save_settings()
        event.accept()

    def cleanup_temp_files(self):
        """清理所有临时文件"""
        if not hasattr(self, 'source_folder') or not self.source_folder:
            return
        
        # 查找并删除所有临时文件
        for root, dirs, files in os.walk(self.source_folder):
            for file in files:
                # 检查是否是临时压缩文件（以_comp结尾的视频文件）
                name, ext = os.path.splitext(file)
                if (name.endswith('_comp') and 
                    ext.lower() in ['.mp4', '.avi', '.mov', '.mkv']):
                    try:
                        temp_file_path = os.path.join(root, file)
                        if os.path.exists(temp_file_path):
                            os.remove(temp_file_path)
                            print(f"已删除临时文件：{temp_file_path}")
                    except Exception as e:
                        print(f"删除临时文件失败：{temp_file_path}, 错误：{e}")

    def on_coef_changed(self, new_value):
        """处理量化系数变化"""
        # 更新警告提示
        if new_value < 0.07 or new_value > 0.15:
            self.coef_warning.setText("警告：当前值超出推荐范围")
        else:
            self.coef_warning.setText("")
        
        if hasattr(self, 'compress_thread') and self.compress_thread is not None:
            self.compress_thread.update_quantization_coef(new_value)
        
        # 保存新的设置
        try:
            settings = {}
            if os.path.exists(self.settings_file):
                with open(self.settings_file, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
            
            settings['quantization_coef'] = new_value
            
            with open(self.settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"保存设置失败：{e}")

    def on_replace_source_changed(self, state):
        """处理替换源文件选项变化"""
        try:
            settings = {}
            if os.path.exists(self.settings_file):
                with open(self.settings_file, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
            
            settings['replace_source'] = bool(state)
            
            with open(self.settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False)
        except Exception as e:
            print(f"保存替换源文件设置失败：{e}")

    def moveEvent(self, event):
        """窗口移动时保存位置"""
        super().moveEvent(event)
        self.save_settings()

    def resizeEvent(self, event):
        """窗口大小改变时保存尺寸"""
        super().resizeEvent(event)
        self.save_settings()

    def handle_item_double_click(self, item, column):
        """处理树形项目双击事件"""
        # 获取存储的文件路径
        file_path = item.data(0, Qt.ItemDataRole.UserRole)  # 从第一列获取文件路径
        if not file_path:  # 如果是文件夹节点
            return
            
        if column in [0, 1]:  # 文件名列或缩略图列
            if os.path.exists(file_path):
                self.open_file(file_path)
        elif column == 6:  # 压缩后大小列
            base_name = os.path.splitext(file_path)[0]
            ext = os.path.splitext(file_path)[1]
            compressed_file = base_name + "_comp" + ext
            if os.path.exists(compressed_file):
                self.open_file(compressed_file)

    def open_file(self, file_path):
        """使用系统默认程序打开文件"""
        try:
            if platform.system() == 'Darwin':  # macOS
                # 使用系统默认播放器打开
                subprocess.run(['open', file_path])
            elif platform.system() == 'Windows':
                os.startfile(file_path)
            else:  # Linux
                subprocess.run(['xdg-open', file_path])
            print(f"正在预览视频：{file_path}")
        except Exception as e:
            print(f"预览视频失败：{e}")

    def toggle_expand_collapse(self):
        """切换展开/折叠状态"""
        # 检查第一个顶级项目的展开状态来决定操作
        is_expanded = False
        for i in range(self.tree.topLevelItemCount()):
            if self.tree.topLevelItem(i).isExpanded():
                is_expanded = True
                break
        
        # 根据当前状态执行相反操作
        if is_expanded:
            self.tree.collapseAll()
            self.expand_button.setText("展开全部")
        else:
            self.tree.expandAll()
            self.expand_button.setText("折叠全部")

    def toggle_thumbnails(self, state):
        """切换缩略图显示状态"""
        show_thumbnails = state == Qt.CheckState.Checked.value
        
        # 停止所有缩略图加载线程
        for thread in self.thumbnail_threads:
            thread.quit()
            thread.wait()
        self.thumbnail_threads.clear()
        
        # 调整缩略图列宽度
        self.tree.setColumnWidth(1, 120 if show_thumbnails else 0)
        
        if show_thumbnails:
            # 如果打开显示，检查并加载缺失的缩略图
            iterator = QTreeWidgetItemIterator(self.tree)
            while iterator.value():
                item = iterator.value()
                if not self.tree.itemWidget(item, 1):  # 如果没有缩略图
                    file_path = item.data(0, Qt.ItemDataRole.UserRole)
                    if file_path:  # 确保是文件项而不是文件夹
                        thread = ThumbnailLoader(file_path, item)
                        thread.thumbnail_ready.connect(self.set_thumbnail)
                        self.thumbnail_threads.append(thread)
                        thread.start()
                iterator += 1
        else:
            # 如果关闭显示，清除所有缩略图
            iterator = QTreeWidgetItemIterator(self.tree)
            while iterator.value():
                item = iterator.value()
                # 移除并删除缩略图控件
                widget = self.tree.itemWidget(item, 1)
                if widget:
                    self.tree.removeItemWidget(item, 1)
                    widget.deleteLater()  # 确保控件被正确删除
                iterator += 1
        
        # 保存设置
        self.save_settings()

    def add_folder_to_tree(self, path, parent=None):
        """添加文件夹到树形控件，包含复选框"""
        if parent is None:
            item = QTreeWidgetItem(self.tree)
        else:
            item = QTreeWidgetItem(parent)
            
        item.setText(0, os.path.basename(path))
        item.setData(0, Qt.ItemDataRole.UserRole, path)
        # 设置复选框
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        item.setCheckState(0, Qt.CheckState.Checked)  # 默认选中
        
        if os.path.isdir(path):
            # 设置文件夹图标
            item.setIcon(0, self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon))
            for child in sorted(os.listdir(path)):
                child_path = os.path.join(path, child)
                if os.path.isfile(child_path):
                    if any(child.lower().endswith(ext) for ext in ['.mp4', '.avi', '.mov', '.mkv']):
                        child_item = QTreeWidgetItem(item)
                        child_item.setText(0, child)
                        child_item.setData(0, Qt.ItemDataRole.UserRole, child_path)
                        # 设置文件图标
                        child_item.setIcon(0, self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon))
                        # 设置复选框
                        child_item.setFlags(child_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                        child_item.setCheckState(0, Qt.CheckState.Checked)  # 默认选中
                elif os.path.isdir(child_path):
                    self.add_folder_to_tree(child_path, item)

        return item

    def on_item_changed(self, item, column):
        """处理项目选中状态变化"""
        # 阻止信号以避免递归
        self.tree.blockSignals(True)
        
        # 如果改变的是选中状态
        if column == 0:
            # 获取当前选中状态
            check_state = item.checkState(0)
            
            # 递归更新所有子项目的状态
            def update_children_state(parent_item, state):
                for i in range(parent_item.childCount()):
                    child = parent_item.child(i)
                    child.setCheckState(0, state)
                    # 递归处理子文件夹
                    if child.childCount() > 0:
                        update_children_state(child, state)
            
            # 更新所有子项目
            update_children_state(item, check_state)
            
            # 递归更新所有父项目的状态
            def update_parent_state(item):
                parent = item.parent()
                if parent:
                    # 检查所有兄弟项目的状态
                    all_checked = True
                    all_unchecked = True
                    partial_checked = False
                    
                    # 递归检查所有子项目
                    def check_children_state(parent_item):
                        nonlocal all_checked, all_unchecked, partial_checked
                        for i in range(parent_item.childCount()):
                            child = parent_item.child(i)
                            child_state = child.checkState(0)
                            
                            if child_state == Qt.CheckState.Checked:
                                all_unchecked = False
                            elif child_state == Qt.CheckState.Unchecked:
                                all_checked = False
                            elif child_state == Qt.CheckState.PartiallyChecked:
                                all_checked = False
                                all_unchecked = False
                                partial_checked = True
                                break
                            
                            # 如果是文件夹，递归检查其子项目
                            if child.childCount() > 0:
                                check_children_state(child)
                    
                    # 检查所有子项目的状态
                    check_children_state(parent)
                    
                    # 设置父项目的状态
                    if all_checked:
                        parent.setCheckState(0, Qt.CheckState.Checked)
                    elif all_unchecked:
                        parent.setCheckState(0, Qt.CheckState.Unchecked)
                    else:
                        parent.setCheckState(0, Qt.CheckState.PartiallyChecked)
                    
                    # 递归更新上层父项目
                    update_parent_state(parent)
            
            # 开始递归更新父项目状态
            update_parent_state(item)
        
        # 恢复信号
        self.tree.blockSignals(False)

        # 更新选中数量
        self.update_selection_count()

    def tree_key_press_event(self, event):
        """处理树形控件的键盘事件"""
        if event.key() == Qt.Key.Key_Space:
            # 获取当前选中的项目
            current_item = self.tree.currentItem()
            if current_item:
                file_path = current_item.data(0, Qt.ItemDataRole.UserRole)
                if file_path and os.path.isfile(file_path):
                    # 检查是否为视频文件
                    ext = os.path.splitext(file_path)[1].lower()
                    if ext in ['.mp4', '.avi', '.mov', '.mkv']:
                        self.preview_video(file_path)
        else:
            # 保持原有的键盘事件处理
            QTreeWidget.keyPressEvent(self.tree, event)

    def preview_video(self, file_path):
        """预览视频文件"""
        try:
            if platform.system() == 'Darwin':  # macOS
                # 使用系统默认播放器打开
                subprocess.run(['open', file_path])
            elif platform.system() == 'Windows':
                os.startfile(file_path)
            else:  # Linux
                subprocess.run(['xdg-open', file_path])
            print(f"正在预览视频：{file_path}")
        except Exception as e:
            print(f"预览视频失败：{e}")

    def select_all_items(self):
        """全选或取消全选所有项目"""
        self.tree.blockSignals(True)  # 暂时阻止信号以提高性能
        
        # 检查当前是否全部选中
        all_checked = True
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            if item.childCount() == 0:  # 只检查文件项目
                if item.checkState(0) != Qt.CheckState.Checked:
                    all_checked = False
                    break
            iterator += 1
        
        # 根据当前状态决定是全选还是取消全选
        new_state = Qt.CheckState.Unchecked if all_checked else Qt.CheckState.Checked
        
        def set_check_state(item, state):
            item.setCheckState(0, state)
            for i in range(item.childCount()):
                set_check_state(item.child(i), state)
        
        # 遍历所有顶层项目
        for i in range(self.tree.topLevelItemCount()):
            set_check_state(self.tree.topLevelItem(i), new_state)
        
        self.tree.blockSignals(False)  # 恢复信号
        # 手动触发一次更新
        if self.tree.topLevelItemCount() > 0:
            self.on_item_changed(self.tree.topLevelItem(0), 0)

    def deselect_all_items(self):
        """取消选择所有项目"""
        self.tree.blockSignals(True)  # 暂时阻止信号以提高性能
        
        def set_check_state(item, state):
            item.setCheckState(0, state)
            for i in range(item.childCount()):
                set_check_state(item.child(i), state)
        
        # 遍历所有顶层项目
        for i in range(self.tree.topLevelItemCount()):
            set_check_state(self.tree.topLevelItem(i), Qt.CheckState.Unchecked)
        
        self.tree.blockSignals(False)  # 恢复信号
        # 手动触发一次更新
        if self.tree.topLevelItemCount() > 0:
            self.on_item_changed(self.tree.topLevelItem(0), 0)

    def invert_selection(self):
        """反选所有项目
        
        算法：
        1. 第一遍：反转所有文件的选中状态，同时记录每个文件夹的子文件统计
        2. 第二遍：根据记录更新文件夹状态（从叶子向上，避免重复计算）
        """
        self.tree.blockSignals(True)
        
        # 用于记录文件夹的直系子文件统计
        folder_stats = {}
        
        def process_item(item):
            """递归处理，返回该文件夹的子文件统计"""
            if item.childCount() == 0:
                # 文件：反转选中状态
                current_state = item.checkState(0)
                new_state = Qt.CheckState.Unchecked if current_state == Qt.CheckState.Checked else Qt.CheckState.Checked
                item.setCheckState(0, new_state)
                return {'checked': 1 if new_state == Qt.CheckState.Checked else 0, 'total': 1}
            else:
                # 文件夹：先处理所有子项，累加统计
                checked = 0
                total = 0
                
                for i in range(item.childCount()):
                    child = item.child(i)
                    child_stats = process_item(child)
                    checked += child_stats['checked']
                    total += child_stats['total']
                
                folder_stats[item] = {'checked': checked, 'total': total}
                return {'checked': checked, 'total': total}
        
        # 第一遍：处理所有顶层项目（反转文件+收集统计）
        for i in range(self.tree.topLevelItemCount()):
            process_item(self.tree.topLevelItem(i))
        
        # 第二遍：更新文件夹复选框状态（从叶子向上）
        def update_folder(item):
            """更新文件夹的复选框状态"""
            if item.childCount() == 0:
                return
            
            # 累加所有子文件夹的统计
            checked = 0
            total = 0
            
            for i in range(item.childCount()):
                child = item.child(i)
                if child.childCount() > 0:
                    # 子文件夹，先更新它
                    update_folder(child)
                    child_stats = folder_stats.get(child, {'checked': 0, 'total': 0})
                    checked += child_stats['checked']
                    total += child_stats['total']
                else:
                    # 直接子文件
                    total += 1
                    if child.checkState(0) == Qt.CheckState.Checked:
                        checked += 1
            
            # 更新当前文件夹状态
            if total > 0:
                if checked == total:
                    item.setCheckState(0, Qt.CheckState.Checked)
                elif checked == 0:
                    item.setCheckState(0, Qt.CheckState.Unchecked)
                else:
                    item.setCheckState(0, Qt.CheckState.PartiallyChecked)
            else:
                item.setCheckState(0, Qt.CheckState.Unchecked)
        
        # 更新所有顶层文件夹
        for i in range(self.tree.topLevelItemCount()):
            top_item = self.tree.topLevelItem(i)
            if top_item.childCount() > 0:
                update_folder(top_item)
        
        self.tree.blockSignals(False)

    def update_status_bar(self):
        """更新状态栏显示当前选中视频的信息"""
        # 停止当前正在运行的工作线程（如果有）
        if self.current_info_worker is not None:
            self.current_info_worker.quit()
            self.current_info_worker.wait()
            self.current_info_worker = None
        
        selected_items = self.tree.selectedItems()
        if not selected_items:
            self.video_info_label.setText("")
            return
            
        current_item = selected_items[0]
        
        # 如果是文件夹，显示文件夹信息
        if current_item.childCount() > 0:
            video_count = 0
            total_size = 0
            
            def count_videos(item):
                nonlocal video_count, total_size
                # 如果是文件
                if item.childCount() == 0:
                    file_path = item.data(0, Qt.ItemDataRole.UserRole)
                    if file_path and os.path.exists(file_path):
                        ext = os.path.splitext(file_path)[1].lower()
                        if ext in ['.mp4', '.avi', '.mov', '.mkv']:
                            video_count += 1
                            try:
                                total_size += os.path.getsize(file_path)
                            except:
                                pass
                # 如果是文件夹，递归处理
                else:
                    for i in range(item.childCount()):
                        count_videos(item.child(i))
            
            # 统计所选文件夹中的视频
            count_videos(current_item)
            
            # 格式化总大小
            def format_size(size_in_bytes):
                # 处理 None、0 或无效值的情况
                try:
                    size = float(size_in_bytes or 0)  # 如果是 None 则使用 0
                except (TypeError, ValueError):
                    return "0 B"
                
                if size == 0:
                    return "0 B"
                    
                for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
                    if size < 1024.0:
                        return f"{size:.2f} {unit}"
                    size /= 1024.0
                return f"{size:.2f} PB"
            
            folder_name = current_item.text(0)
            total_size_str = format_size(total_size)
            self.video_info_label.setText(f"文件夹: {folder_name} | 包含视频: {video_count} 个 | 总大小: {total_size_str}")
            return
        else:
            self.video_info_label.setText("")
            
        # 如果是视频文件，显示视频信息
        file_path = current_item.data(0, Qt.ItemDataRole.UserRole)
        if not file_path or not os.path.exists(file_path):
            self.video_info_label.setText("")
            return
        
        # 创建并启动新的工作线程获取视频信息
        self.current_info_worker = VideoInfoWorker(file_path)
        self.current_info_worker.info_ready.connect(self.video_info_label.setText)
        self.current_info_worker.start()

    def update_selection_count(self, item=None, column=None):
        """更新选中视频数量显示"""
        checked_count = 0
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item = iterator.value()
            if item.childCount() == 0 and item.checkState(0) == Qt.CheckState.Checked:  # 只统计选中的文件
                checked_count += 1
            iterator += 1
        
        self.selection_info_label.setText(f"已选择: {checked_count} 个视频")

    def init_database(self):
        """初始化SQLite数据库"""
        try:
            self.conn = sqlite3.connect('compression_history.db')
            cursor = self.conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS compression_history (
                    file_path TEXT PRIMARY KEY,
                    file_name TEXT,
                    duration TEXT,
                    original_size INTEGER,
                    original_bitrate REAL,
                    target_bitrate REAL,
                    compressed_size INTEGER,
                    compression_ratio REAL,
                    impact_level TEXT,
                    status TEXT,
                    compression_time TEXT
                )
            ''')
            self.conn.commit()
        except Exception as e:
            print(f"初始化数据库失败：{e}")

    def on_cpu_changed(self, new_value):
        """处理 CPU 核心数变化"""
        try:
            settings = {}
            if os.path.exists(self.settings_file):
                with open(self.settings_file, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
            
            settings['cpu_cores'] = new_value
            
            with open(self.settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False, indent=4)
            
            # 如果压缩线程正在运行，更新其 CPU 核心数设置
            if hasattr(self, 'compress_thread') and self.compress_thread is not None:
                self.compress_thread.update_cpu_cores(new_value)
        except Exception as e:
            print(f"保存 CPU 核心数设置失败：{e}")

    def create_menus(self):
        """创建菜单栏"""
        menubar = self.menuBar()
        
        # 文件菜单
        file_menu = menubar.addMenu('文件')
        
        # 打开文件夹
        open_folder_action = QAction('打开文件夹', self)
        open_folder_action.setShortcut('Ctrl+O')
        open_folder_action.triggered.connect(self.select_source_folder)
        file_menu.addAction(open_folder_action)
        
        # 打开数据路径
        open_data_path_action = QAction('打开数据路径', self)
        open_data_path_action.triggered.connect(self.open_data_path)
        file_menu.addAction(open_data_path_action)
        
        # 选择菜单
        select_menu = menubar.addMenu('选择')
        
        # 全部展开
        expand_all_action = QAction('全部展开', self)
        expand_all_action.triggered.connect(self.expand_all)
        select_menu.addAction(expand_all_action)
        
        # 全部折叠
        collapse_all_action = QAction('全部折叠', self)
        collapse_all_action.triggered.connect(self.collapse_all)
        select_menu.addAction(collapse_all_action)
        
        # 添加分割线
        select_menu.addSeparator()
        
        # 全选
        select_all_action = QAction('全选', self)
        select_all_action.setShortcut('Ctrl+A')
        select_all_action.triggered.connect(self.select_all)
        select_menu.addAction(select_all_action)
        
        # 取消选择
        deselect_all_action = QAction('取消选择', self)
        deselect_all_action.setShortcut('Ctrl+D')  # 添加快捷键
        deselect_all_action.triggered.connect(self.deselect_all)
        select_menu.addAction(deselect_all_action)
        
        # 反选
        invert_selection_action = QAction('反选', self)
        invert_selection_action.triggered.connect(self.invert_selection)
        select_menu.addAction(invert_selection_action)

    def open_data_path(self):
        """打开数据文件所在路径"""
        data_path = os.path.dirname(os.path.abspath(self.settings_file))
        if sys.platform == 'win32':
            os.startfile(data_path)
        elif sys.platform == 'darwin':  # macOS
            subprocess.run(['open', data_path])
        else:  # linux
            subprocess.run(['xdg-open', data_path])

    def expand_all(self):
        """展开所有节点"""
        self.tree.expandAll()

    def collapse_all(self):
        """折叠所有节点"""
        self.tree.collapseAll()

    def select_all(self):
        """全选所有项目"""
        def set_check_state(item, state):
            item.setCheckState(0, state)
            for i in range(item.childCount()):
                set_check_state(item.child(i), state)
        
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            set_check_state(root.child(i), Qt.CheckState.Checked)

    def invert_selection(self):
        """反选所有项目"""
        def invert_check_state(item):
            # 如果是文件项目（没有子项）
            if item.childCount() == 0:
                current_state = item.checkState(0)
                new_state = Qt.CheckState.Unchecked if current_state == Qt.CheckState.Checked else Qt.CheckState.Checked
                item.setCheckState(0, new_state)
            # 如果是文件夹，递归处理子项
            for i in range(item.childCount()):
                invert_check_state(item.child(i))
        
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            invert_check_state(root.child(i))

    # 添加取消选择的方法
    def deselect_all(self):
        """取消选择所有项目"""
        def set_check_state(item, state):
            item.setCheckState(0, state)
            for i in range(item.childCount()):
                set_check_state(item.child(i), state)
        
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            set_check_state(root.child(i), Qt.CheckState.Unchecked)

def format_size(size_in_bytes):
    """格式化文件大小显示"""
    # 处理 None、0 或无效值的情况
    try:
        size = float(size_in_bytes or 0)  # 如果是 None 则使用 0
    except (TypeError, ValueError):
        return "0 B"
    
    if size == 0:
        return "0 B"
        
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} PB"

if __name__ == "__main__":
    app = QApplication([])
    window = MainWindow()
    window.show()
    app.exec()