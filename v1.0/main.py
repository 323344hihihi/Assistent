'''
本版本为模块化接口化尝试。
关于读写文本和数据库，先尝试让API全部返回string类型，输入也用string。
'''
import DB
import Docs
import RAG
import Formate

while(1):
	print('''\n___Hello, I am your assistent! What can I help you?___\n
	
 available functions:
 
 a.Create a classes table.
 
 b.Print a classes table.

 c.Write a diary.
 
 Please type a lowercase character:
 ''')
	try:
		option = input()
	except Exception :
		print("Error input! Please try again.")
	
	if option == 'a' :
		title = input("Type the title:")
		create_classes_table(title)

	elif option == 'c' :
		content = []
		while(True):
			Type = input("Please type your idea:")
			content.append(Type)
			if Type == '':
				break
		create_a_event(input("\ntype the title:"), input("\ntype the date:"), content)
