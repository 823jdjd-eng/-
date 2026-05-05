# 阿里云轻量服务器部署说明

目标：把本地 Flask 网站部署到公网服务器，让别人可以通过浏览器访问和登录。

当前服务器公网 IP：

```text
106.15.226.209
```

## 1. 阿里云防火墙放行端口

在阿里云轻量应用服务器控制台进入「防火墙」，添加：

```text
22    SSH 远程连接
80    HTTP 网站访问
443   HTTPS 网站访问
8888  宝塔面板
5000  临时测试 Flask，可部署完成后关闭
```

正式上线后，用户只访问 80/443，5000 不需要暴露给外网。

## 2. 登录宝塔面板

浏览器打开：

```text
http://106.15.226.209:8888
```

如果打不开，先确认防火墙已放行 8888。

## 3. 上传或拉取代码

推荐使用 GitHub：

```bash
cd /www/wwwroot
git clone 你的GitHub仓库地址 artcoach
cd /www/wwwroot/artcoach
```

也可以在宝塔「文件」里直接上传项目压缩包，然后解压到：

```text
/www/wwwroot/artcoach
```

不要上传这些本地私密/临时文件：

```text
data/
static/uploads/
__pycache__/
flask.*.log
```

项目的 `.gitignore` 已经忽略了这些内容。

## 4. 安装 Python 依赖

进入项目目录：

```bash
cd /www/wwwroot/artcoach
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 5. 配置环境变量

不要把 API Key 写到 GitHub。服务器上用环境变量配置：

```bash
export APP_SECRET_KEY="换成一串很长的随机字符"
export ZHIPUAI_API_KEY="你的智谱AI接口密钥"
export ZHIPUAI_MODEL="glm-4v-plus"
export AUTO_OPEN_BROWSER=0
```

如果用宝塔 Python 项目管理器，可以在项目的「环境变量」里添加：

```text
APP_SECRET_KEY=换成一串很长的随机字符
ZHIPUAI_API_KEY=你的智谱AI接口密钥
ZHIPUAI_MODEL=glm-4v-plus
AUTO_OPEN_BROWSER=0
```

## 6. 首次测试运行

```bash
cd /www/wwwroot/artcoach
source venv/bin/activate
python app.py
```

浏览器访问：

```text
http://106.15.226.209:5000
```

能打开就说明代码和依赖没问题。测试完成后按 `Ctrl+C` 停止。

## 7. 正式运行

正式运行建议使用 Gunicorn：

```bash
cd /www/wwwroot/artcoach
source venv/bin/activate
gunicorn -c gunicorn.conf.py app:app
```

如果使用宝塔「Python 项目管理器」，启动命令填：

```bash
gunicorn -c gunicorn.conf.py app:app
```

项目目录填：

```text
/www/wwwroot/artcoach
```

运行用户建议使用：

```text
www
```

## 8. 配置 Nginx 反向代理

在宝塔「网站」中新建站点，域名暂时可以填：

```text
106.15.226.209
```

如果有域名，就填你的域名，例如：

```text
www.example.com
```

反向代理到：

```text
http://127.0.0.1:5000
```

Nginx 关键配置：

```nginx
location / {
    proxy_pass http://127.0.0.1:5000;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

配置完成后，访问：

```text
http://106.15.226.209
```

应该能打开网站。

## 9. 让所有人登录

部署后，别人可以通过公网地址打开：

```text
http://106.15.226.209
```

系统已有注册入口，用户可以自行注册学生、教师、家长账号。

演示账号：

```text
学生：student@demo.com / 123456
教师：teacher@demo.com / 123456
家长：parent@demo.com / 123456
```

## 10. 后续接微信小程序

微信小程序正式接入需要 HTTPS 域名，不建议直接使用 IP。

上线顺序：

```text
先用 http://106.15.226.209 测试
再绑定域名
再申请 HTTPS 证书
最后配置微信小程序 web-view 业务域名
```

小程序页面可以先用：

```xml
<web-view src="https://你的域名"></web-view>
```

