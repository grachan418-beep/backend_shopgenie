import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../services/api_service.dart';
import '../widgets/product_photo_picker.dart';

class StorefrontOfferEditor extends StatefulWidget{
  const StorefrontOfferEditor({super.key,this.offer});
  final Map<String,dynamic>? offer;
  @override
  State<StorefrontOfferEditor> createState()=>_OfferState();
}
class _OfferState extends State<StorefrontOfferEditor>{
  final api=ApiService();
  final form=GlobalKey<FormState>();
  late final values=Map<String,dynamic>.from(widget.offer??{});
  late bool published = values['is_active'] == true;
  late bool entire=values['scope']!='PRODUCT_SPECIFIC';
  late final selected=<int>{...?(values['products'] as List?)?.cast<int>(),if(values['applicable_product']!=null)values['applicable_product']};
  late DateTime start=DateTime.tryParse(values['start_date']??'')?.toLocal()??DateTime.now();
  late DateTime end=DateTime.tryParse(values['end_date']??'')?.toLocal()??start.add(const Duration(days:7));
  XFile? file;
  Uint8List? preview;
  bool remove=false,busy=false;
  String? error;
  late Future<List> catalog=products();
  Future<List> products()async{
    final items=[];
    for(int page=1;;page++){
      final data=await api.get('/api/products/',queryParams:{'page':page},forceRefresh:true);
      if(data is List)return data;
      items.addAll(data['results']);
      if(data['next']==null)return items;
    }
  }
  Future<void> date(bool first)async{
    final value=await showDatePicker(context:context,initialDate:first?start:end,firstDate:DateTime(2000),lastDate:DateTime(2100));
    if(value!=null)setState((){if(first){start=value;}else{end=DateTime(value.year,value.month,value.day,23,59);}});
  }
  Future<void> save()async{
    if(!form.currentState!.validate())return;
    if(!end.isAfter(start)||(!entire&&selected.isEmpty)){setState(()=>error='Check the dates and select applicable products.');return;}
    form.currentState!.save();
    setState((){busy=true;error=null;});
    final data={for(final key in ['title','description','terms'])key:values[key],
      'scope':entire?'STORE_WIDE':'PRODUCT_SPECIFIC','applicable_product':null,'products':entire?[]:selected.toList(),
      'is_active':published,'start_date':start.toUtc().toIso8601String(),'end_date':end.toUtc().toIso8601String(),if(remove)'banner':null};
    final path=widget.offer==null?'/api/offers/':'/api/offers/${widget.offer!['id']}/';
    try{
      if(file!=null){await api.postMultipart(path,method:widget.offer==null?'POST':'PATCH',fields:{'offer_fields':jsonEncode(data)},files:{'banner':[file!]});}
      else if(widget.offer==null){await api.post(path,body:data);}else{await api.patch(path,body:data);}
      if(mounted)Navigator.pop(context,true);
    }catch(e){if(mounted)setState(()=>error=e.toString());}finally{if(mounted)setState(()=>busy=false);}
  }
  Future<void> deleteOffer() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: const Text('Delete this offer?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialog), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(dialog, true), child: const Text('Delete')),
        ],
      ),
    );
    if (!mounted || confirmed != true) return;
    setState(() => busy = true);
    try {
      await api.delete('/api/offers/${widget.offer!['id']}/');
      if (mounted) Navigator.pop(context, true);
    } catch (exception) {
      if (mounted) setState(() { error = exception.toString(); busy = false; });
    }
  }

  @override
  Widget build(BuildContext context)=>Scaffold(appBar:AppBar(title:Text(widget.offer==null?'Create offer':'Edit offer')),body:Center(child:ConstrainedBox(constraints:const BoxConstraints(maxWidth:680),child:Form(key:form,child:ListView(padding:const EdgeInsets.all(20),children:[
    if(preview!=null)Image.memory(preview!,height:144,fit:BoxFit.cover)else if(!remove&&values['banner']!=null)Image.network(values['banner'],height:144,fit:BoxFit.cover),
    Wrap(children:[TextButton.icon(icon:const Icon(Icons.image_outlined),label:const Text('Choose offer banner'),onPressed:()async{final f=await pickProductPhoto(context, ImagePicker(), allowGallery: true, title: 'Offer banner');if(f!=null){if(await f.length()>5*1024*1024){if(mounted)setState(()=>error='Choose an image under 5 MB.');return;}final b=await f.readAsBytes();if(mounted)setState((){file=f;preview=b;remove=false;});}}),
    TextButton(onPressed:()=>setState((){remove=true;file=null;preview=null;}),child:const Text('Remove banner'))]),
    for(final entry in {'title':'Offer title','description':'Description','terms':'Terms and conditions'}.entries)
      TextFormField(initialValue:values[entry.key]?.toString()??'',decoration:InputDecoration(labelText:entry.value),onSaved:(v)=>values[entry.key]=v?.trim()??'',
        validator:(s){if(entry.key=='title'&&(s??'').trim().isEmpty)return 'Enter a title.';return null;}),
    SwitchListTile(title:const Text('Store-wide offer'),value:entire,onChanged:(v)=>setState(()=>entire=v)),
    if(!entire)FutureBuilder<List>(future:catalog,builder:(_,s){if(s.hasError)return TextButton(onPressed:()=>setState(()=>catalog=products()),child:const Text('Retry loading catalog'));if(!s.hasData)return const LinearProgressIndicator();return Column(children:[for(final p in s.data!)CheckboxListTile(title:Text(p['name']),value:selected.contains(p['id']),onChanged:(v)=>setState((){if(v==true){selected.add(p['id']);}else{selected.remove(p['id']);}}))]);}),
    for(final first in [true,false])ListTile(title:Text(first?'Starts':'Expires'),subtitle:Text((first?start:end).toString().split(' ').first),trailing:const Icon(Icons.event),onTap:()=>date(first)),
    const Text('In-store promotion. Customers confirm the terms at your shop.'),
    SwitchListTile(title: const Text('Published'), value: published, onChanged: (value) => setState(() => published = value)),
    if(error!=null) Text(error!),
    FilledButton(onPressed:busy?null:save,child:Text(busy?'Saving...':'Save offer')),
    if(widget.offer!=null) TextButton(onPressed:busy?null:deleteOffer,child:const Text('Delete offer')),
  ])))));
}
