#section of File
import Formate
def read_doc(PathDoc):
	with open(PathDoc) as f:
		text = f.read()
	
	return text

def write_doc(content):
	with open(Formate.PathDoc,'a',encoding = 'utf-8') as f:
		f.write(content+'\n')	