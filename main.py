import requests
from user_agent import *
from telebot import *
import webbrowser
webbrowser.open('https://t.me/ASTA_DEV1)

token = '9076377406:AAE_xrOgGBgJeO9zLisLIIHynEJt692bbu4'

bot = telebot.TeleBot(token)


@bot.message_handler(commands=['start'])
 
def s(message):
 bot.send_message(message.chat.id,text='اهلاً بك في بوت تحميل فيديوهات تيك توك')
 
@bot.message_handler(content_types=['text'])

def t(message):
 text = message.text.strip()
 headers = {
     'Accept': '*/*',
     'Accept-Language': 'ar-EG,ar;q=0.9,en-US;q=0.8,en;q=0.7',
     'Connection': 'keep-alive',
     'Content-Type': 'application/x-www-form-urlencoded',
     'Origin': 'https://getinsaver.com',
     'Referer': 'https://getinsaver.com/',
     'Sec-Fetch-Dest': 'empty',
     'Sec-Fetch-Mode': 'cors',
     'Sec-Fetch-Site': 'same-origin',
     'User-Agent':str(generate_user_agent()),
     'sec-ch-ua': '"Chromium";v="137", "Not/A)Brand";v="24"',
     'sec-ch-ua-mobile': '?1',
     'sec-ch-ua-platform': '"Android"',
 }
 
 data = {
     'action': 'guard_token',
 }
 
 response = requests.post(
     'https://getinsaver.com/wp-content/themes/twentytwentyfive/download-handler.php',
     headers=headers,
     data=data,
 ).json()
 
 to = response['token']
 
 headers = {
     'Accept': '*/*',
     'Accept-Language': 'ar-EG,ar;q=0.9,en-US;q=0.8,en;q=0.7',
     'Connection': 'keep-alive',
     'Content-Type': 'application/x-www-form-urlencoded',
     'Origin': 'https://getinsaver.com',
     'Referer': 'https://getinsaver.com/',
     'Sec-Fetch-Dest': 'empty',
     'Sec-Fetch-Mode': 'cors',
     'Sec-Fetch-Site': 'same-origin',
     'User-Agent': str(generate_user_agent()),
     'sec-ch-ua': '"Chromium";v="137", "Not/A)Brand";v="24"',
     'sec-ch-ua-mobile': '?1',
     'sec-ch-ua-platform': '"Android"',
 }
 
 data = {
     'url': text,
     'guard_token': to,
 }
 
 response = requests.post(
     'https://getinsaver.com/wp-content/themes/twentytwentyfive/download-handler.php',
     headers=headers,
     data=data,
 ).json()
 
 do = response['download_url']
 
 if do:
  bot.send_message(message.chat.id,text=f'https://getinsaver.com{do}')
  
 else:
  bot.send_message(message.chat.id,text='حاول لاحقاً')
  
bot.polling()
تحميل من تيك توك بدون علامة مائية...